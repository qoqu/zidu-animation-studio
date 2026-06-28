#!/usr/bin/env python3
"""
stage7_breaker.py — 三重熔断器（决策 3 落地）

三重熔断：
  1. 单 batch 拒绝率 > 40% → TRIP
  2. 同资产连续 2 次 rejected → TRIP
  3. 累计成本 > 绝对上限 → TRIP

升级：
  - 同资产连续 3 次 rejected → ESCALATE（建议重做资产）

成本上限（默认）：
  - trial 阶段：10 元
  - 单集：100 元
  - 季：1000 元

状态可持久化到 ctl/breaker_state.json，支持断点续跑。
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import json
import sys
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path


# ════════════════════════════════════════════════════════════════
# 状态枚举
# ════════════════════════════════════════════════════════════════

class BreakerDecision(str, Enum):
    PASS = "pass"               # 继续
    TRIP = "trip"               # 熔断
    ESCALATE = "escalate"       # 升级（资产重做建议）


@dataclass
class BreakerStatus:
    """单次 check 的结果"""
    decision: BreakerDecision
    reason: str
    asset_id: str | None = None
    cost_yuan: float = 0.0
    reject_rate: float = 0.0
    details: dict = field(default_factory=dict)

    def is_blocking(self) -> bool:
        return self.decision in {BreakerDecision.TRIP}

    def should_print(self) -> bool:
        return self.decision != BreakerDecision.PASS

    def to_dict(self) -> dict:
        d = asdict(self)
        d["decision"] = self.decision.value
        return d


# ════════════════════════════════════════════════════════════════
# 熔断器
# ════════════════════════════════════════════════════════════════

@dataclass
class BreakerConfig:
    reject_rate_threshold: float = 0.40
    asset_consecutive_threshold: int = 2  # 触发 TRIP
    asset_escalate_threshold: int = 3     # 触发 ESCALATE
    trial_cost_limit: float = 10.0
    episode_cost_limit: float = 100.0
    season_cost_limit: float = 1000.0


class CircuitBreaker:
    """
    三重熔断器。

    使用：
      cb = CircuitBreaker.load(project) or CircuitBreaker(config)
      for batch in batches:
          results = run_batch(batch)
          status = cb.check_batch(results)
          if status.is_blocking():
              break
      cb.save(project)
    """

    def __init__(self, config: BreakerConfig | None = None):
        self.config = config or BreakerConfig()
        self.cumulative_cost: float = 0.0
        # asset_id → 连续失败次数（成功后归零）
        self.asset_consecutive_failures: dict[str, int] = {}
        # asset_id → 累计成功次数
        self.asset_successes: dict[str, int] = {}
        # asset_id → 累计失败次数
        self.asset_total_failures: dict[str, int] = {}
        # 历史 batches
        self.batches: list[dict] = []

    # ── 单 batch 检查 ──

    def check_batch(self, batch_results: list) -> BreakerStatus:
        """
        检查一个 batch 的所有结果。
        batch_results: list[GenerateResult]
        """
        if not batch_results:
            return BreakerStatus(BreakerDecision.PASS, "空 batch")

        # 累计成本
        batch_cost = sum(r.cost_yuan for r in batch_results)
        self.cumulative_cost += batch_cost

        # 更新 per-asset 统计
        for r in batch_results:
            if r.success:
                self.asset_successes[r.asset_id] = self.asset_successes.get(r.asset_id, 0) + 1
                self.asset_consecutive_failures[r.asset_id] = 0
            else:
                self.asset_total_failures[r.asset_id] = self.asset_total_failures.get(r.asset_id, 0) + 1
                self.asset_consecutive_failures[r.asset_id] = self.asset_consecutive_failures.get(r.asset_id, 0) + 1

        # 拒绝率
        fail_count = sum(1 for r in batch_results if not r.success)
        reject_rate = fail_count / len(batch_results)

        # 记录 batch
        self.batches.append({
            "size": len(batch_results),
            "fails": fail_count,
            "reject_rate": reject_rate,
            "cost_yuan": batch_cost,
        })

        # 1. 拒绝率熔断
        if reject_rate > self.config.reject_rate_threshold:
            return BreakerStatus(
                BreakerDecision.TRIP,
                f"Batch 拒绝率 {reject_rate:.1%} 超过 {self.config.reject_rate_threshold:.0%}",
                cost_yuan=self.cumulative_cost,
                reject_rate=reject_rate,
                details={"batch_size": len(batch_results), "fails": fail_count},
            )

        # 2. 资产连续失败熔断 / 升级
        worst_asset = max(
            self.asset_consecutive_failures.items(),
            key=lambda x: x[1],
            default=(None, 0),
        )
        asset_id, fail_streak = worst_asset
        if fail_streak >= self.config.asset_escalate_threshold:
            return BreakerStatus(
                BreakerDecision.ESCALATE,
                f"资产 {asset_id} 连续失败 {fail_streak} 次，建议重做资产（升级）",
                asset_id=asset_id,
                cost_yuan=self.cumulative_cost,
                reject_rate=reject_rate,
                details={"asset_streak": fail_streak},
            )
        if fail_streak >= self.config.asset_consecutive_threshold:
            return BreakerStatus(
                BreakerDecision.TRIP,
                f"资产 {asset_id} 连续失败 {fail_streak} 次（≥{self.config.asset_consecutive_threshold}），熔断",
                asset_id=asset_id,
                cost_yuan=self.cumulative_cost,
                reject_rate=reject_rate,
                details={"asset_streak": fail_streak},
            )

        # 3. 绝对成本熔断（用 trial 上限，可按阶段切换）
        if self.cumulative_cost > self.config.trial_cost_limit:
            return BreakerStatus(
                BreakerDecision.TRIP,
                f"累计成本 RMB{self.cumulative_cost:.2f} 超过 trial 上限 RMB{self.config.trial_cost_limit:.0f}",
                cost_yuan=self.cumulative_cost,
                reject_rate=reject_rate,
                details={"limit_type": "trial"},
            )

        return BreakerStatus(
            BreakerDecision.PASS,
            f"OK（{len(batch_results)} 个，本批 RMB{batch_cost:.2f}，累计 RMB{self.cumulative_cost:.2f}）",
            cost_yuan=self.cumulative_cost,
            reject_rate=reject_rate,
        )

    # ── 持久化 ──

    def to_dict(self) -> dict:
        return {
            "config": asdict(self.config),
            "cumulative_cost": self.cumulative_cost,
            "asset_consecutive_failures": self.asset_consecutive_failures,
            "asset_successes": self.asset_successes,
            "asset_total_failures": self.asset_total_failures,
            "batches": self.batches,
        }

    def save(self, project: Path) -> Path:
        out = project / "ctl" / "breaker_state.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return out

    @classmethod
    def load(cls, project: Path) -> "CircuitBreaker | None":
        path = project / "ctl" / "breaker_state.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        cb = cls(config=BreakerConfig(**data.get("config", {})))
        cb.cumulative_cost = data.get("cumulative_cost", 0.0)
        cb.asset_consecutive_failures = data.get("asset_consecutive_failures", {})
        cb.asset_successes = data.get("asset_successes", {})
        cb.asset_total_failures = data.get("asset_total_failures", {})
        cb.batches = data.get("batches", [])
        return cb

    def summary(self) -> str:
        n_batches = len(self.batches)
        n_success = sum(self.asset_successes.values())
        n_fail = sum(self.asset_total_failures.values())
        return (
            f"Breaker: {n_batches} batches, "
            f"成功 {n_success}, 失败 {n_fail}, "
            f"累计成本 RMB{self.cumulative_cost:.2f}"
        )


# ════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(description="熔断器状态查看")
    parser.add_argument("project", help="项目目录")
    parser.add_argument("--reset", action="store_true", help="重置熔断器")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if args.reset:
        state_path = project / "ctl" / "breaker_state.json"
        if state_path.exists():
            state_path.unlink()
        print(f"OK 熔断器状态已重置：{state_path}")
        return 0

    cb = CircuitBreaker.load(project)
    if cb is None:
        print("无熔断器状态文件（首次运行）")
        return 0

    print(cb.summary())
    if cb.asset_consecutive_failures:
        print("  资产连续失败：")
        for aid, n in sorted(cb.asset_consecutive_failures.items(), key=lambda x: -x[1]):
            if n > 0:
                print(f"    {aid}: {n} 次")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
