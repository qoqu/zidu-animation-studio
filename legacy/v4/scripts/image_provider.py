#!/usr/bin/env python3
"""
image_provider.py — 图像生成 Provider 抽象层（决策 4 落地）

提供：
  - ImageProvider: 抽象基类
  - DashScopeProvider: qwen-image-plus-2026-01-09（默认 0.2元/张，支持 i2i）
  - DryRunProvider: 不发请求，写占位 PNG + 模拟成本（用于无 API key 时端到端跑通）

所有 Provider 输出统一的 GenerateResult 供 Breaker 统计。
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import json
import os
import ssl
import time
import urllib.error
import urllib.request
import uuid
import zlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


# ════════════════════════════════════════════════════════════════
# 通用结果
# ════════════════════════════════════════════════════════════════

@dataclass
class GenerateResult:
    """单次生成结果（供 Breaker 聚合）"""
    success: bool
    asset_id: str
    provider_name: str
    cost_yuan: float
    duration_seconds: float
    image_url: str | None = None
    local_path: str | None = None
    error: str | None = None
    is_i2i: bool = False
    reference_count: int = 0
    raw_response: dict[str, Any] | None = None

    def to_dict(self) -> dict:
        return asdict(self)


# ════════════════════════════════════════════════════════════════
# 抽象基类
# ════════════════════════════════════════════════════════════════

class ImageProvider(ABC):
    """图像生成 Provider 抽象接口"""

    name: str = "base"
    type: str = "image"  # image/video/audio
    cost_per_call: float = 0.0  # 每次生成成本（元）
    supports_i2i: bool = False
    model: str = ""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        asset_id: str,
        size: str = "1664*928",
        reference_image_urls: list[str] | None = None,
    ) -> GenerateResult:
        """
        生成图像。
        reference_image_urls: i2i 参考图 URL 列表（决策 4 强化 i2i）
        """


# ════════════════════════════════════════════════════════════════
# DashScope Provider（决策 4 默认）
# ════════════════════════════════════════════════════════════════

class DashScopeProvider(ImageProvider):
    """
    阿里云百炼 qwen-image-plus-2026-01-09（决策 4 选定）

    费用：约 0.2元/张
    支持尺寸：1664*928 (16:9), 1472*1104 (4:3), 1328*1328 (1:1), 1104*1472 (3:4), 928*1664 (9:16)
    支持 i2i：在 messages.content 里加 {"image": "url"} 项即可
    """

    name = "dashscope"
    type = "image"
    cost_per_call = 0.2
    supports_i2i = True
    model = "qwen-image-plus-2026-01-09"

    ENDPOINT = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"

    def __init__(self, api_key: str | None = None, verify_ssl: bool = False):
        self.api_key = api_key or os.environ.get("DASHSCOPE_API_KEY", "")
        self.verify_ssl = verify_ssl
        # v3.0: IMAGE_MODEL env var 覆盖 class default（测试闭环用 qwen-image）
        env_model = os.environ.get("IMAGE_MODEL")
        if env_model:
            self.model = env_model

    def generate(
        self,
        prompt: str,
        asset_id: str,
        size: str = "1664*928",
        reference_image_urls: list[str] | None = None,
    ) -> GenerateResult:
        started = time.time()
        is_i2i = bool(reference_image_urls)

        if not self.api_key:
            return GenerateResult(
                success=False,
                asset_id=asset_id,
                provider_name=self.name,
                cost_yuan=0.0,
                duration_seconds=time.time() - started,
                error="DASHSCOPE_API_KEY 环境变量未设置",
                is_i2i=is_i2i,
            )

        # 构造 content 列表
        content: list[dict] = [{"text": prompt}]
        if reference_image_urls:
            for url in reference_image_urls[:4]:  # 限 4 张
                content.append({"image": url})

        payload = {
            "model": self.model,
            "input": {
                "messages": [
                    {"role": "user", "content": content}
                ]
            },
            "parameters": {"size": size},
        }

        try:
            ctx = ssl.create_default_context()
            if not self.verify_ssl:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                self.ENDPOINT,
                data=data,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=120, context=ctx) as resp:
                body = json.loads(resp.read())
                choices = body.get("output", {}).get("choices", [])
                if not choices:
                    return GenerateResult(
                        success=False,
                        asset_id=asset_id,
                        provider_name=self.name,
                        cost_yuan=0.0,
                        duration_seconds=time.time() - started,
                        error="API 响应无 choices",
                        is_i2i=is_i2i,
                        raw_response=body,
                    )
                for item in choices[0].get("message", {}).get("content", []):
                    if "image" in item:
                        return GenerateResult(
                            success=True,
                            asset_id=asset_id,
                            provider_name=self.name,
                            cost_yuan=self.cost_per_call,
                            duration_seconds=time.time() - started,
                            image_url=item["image"],
                            is_i2i=is_i2i,
                            reference_count=len(reference_image_urls or []),
                            raw_response=body,
                        )
                return GenerateResult(
                    success=False,
                    asset_id=asset_id,
                    provider_name=self.name,
                    cost_yuan=0.0,
                    duration_seconds=time.time() - started,
                    error="API 响应 content 中无 image",
                    is_i2i=is_i2i,
                    raw_response=body,
                )
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")[:400]
            return GenerateResult(
                success=False,
                asset_id=asset_id,
                provider_name=self.name,
                cost_yuan=0.0,
                duration_seconds=time.time() - started,
                error=f"HTTP {e.code}: {err}",
                is_i2i=is_i2i,
            )
        except Exception as e:
            return GenerateResult(
                success=False,
                asset_id=asset_id,
                provider_name=self.name,
                cost_yuan=0.0,
                duration_seconds=time.time() - started,
                error=f"{type(e).__name__}: {e}",
                is_i2i=is_i2i,
            )


# ════════════════════════════════════════════════════════════════
# DryRun Provider（无 API key 端到端验证用）
# ════════════════════════════════════════════════════════════════

class DryRunProvider(ImageProvider):
    """
    不调用任何 API 的占位实现。

    行为：
      - 把 prompt 写到 assets/.../DRYRUN_PROMPT.txt（用于人工核对）
      - 生成一张最小的 64x64 单色 PNG（zlib 压缩，手工构造）
      - 仍按 cost_per_call 计入成本（模拟真实计费）
      - 随机 5% 失败率（模拟 provider 偶发失败）
    """

    name = "dry-run"
    type = "image"
    cost_per_call = 0.2  # 模拟真实成本
    supports_i2i = True
    model = "dry-run"

    def __init__(self, failure_rate: float = 0.05, seed: int | None = None):
        import random
        self._random = random.Random(seed)
        self.failure_rate = failure_rate

    def generate(
        self,
        prompt: str,
        asset_id: str,
        size: str = "1664*928",
        reference_image_urls: list[str] | None = None,
    ) -> GenerateResult:
        started = time.time()
        is_i2i = bool(reference_image_urls)

        # 模拟失败
        if self._random.random() < self.failure_rate:
            return GenerateResult(
                success=False,
                asset_id=asset_id,
                provider_name=self.name,
                cost_yuan=0.0,
                duration_seconds=time.time() - started,
                error="DryRun 模拟失败（5% 概率）",
                is_i2i=is_i2i,
            )

        # 输出目录
        out_dir = self._output_dir_for(asset_id)
        out_dir.mkdir(parents=True, exist_ok=True)

        # 写 prompt 副本
        prompt_copy = out_dir / "DRYRUN_PROMPT.txt"
        prompt_copy.write_text(
            f"# DryRun @ {asset_id}\n# size: {size}\n# i2i: {is_i2i} "
            f"(refs={len(reference_image_urls or [])})\n\n{prompt}\n",
            encoding="utf-8",
        )

        # 生成最小 PNG（64x64 灰色）
        png_path = out_dir / f"dryrun_{uuid.uuid4().hex[:8]}.png"
        png_bytes = self._make_placeholder_png()
        png_path.write_bytes(png_bytes)

        return GenerateResult(
            success=True,
            asset_id=asset_id,
            provider_name=self.name,
            cost_yuan=self.cost_per_call,
            duration_seconds=time.time() - started,
            image_url=f"file://{png_path}",
            local_path=str(png_path),
            is_i2i=is_i2i,
            reference_count=len(reference_image_urls or []),
            raw_response={"dry_run": True, "prompt_chars": len(prompt)},
        )

    @staticmethod
    def _output_dir_for(asset_id: str) -> Path:
        """根据 asset_id 推断输出目录（与 stage7_* 保持一致）"""
        # asset_id 前缀：C=character, S=scene, P=prop, SB=storyboard, SH=shot
        prefix = asset_id[:2] if asset_id[:2] in {"SH"} else asset_id[:1]
        type_map = {
            "C": "character",
            "S": "scene",
            "P": "prop",
            "SB": "storyboard",
            "SH": "shot",
        }
        type_name = type_map.get(prefix, "other")
        if prefix == "SH":
            return Path("assets/shot") / asset_id
        return Path(f"assets/{type_name}") / asset_id

    @staticmethod
    def _make_placeholder_png(width: int = 64, height: int = 64) -> bytes:
        """手工构造最小 PNG（避免引入 PIL 依赖）"""
        def chunk(typ: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(typ + data) & 0xFFFFFFFF
            return len(data).to_bytes(4, "big") + typ + data + crc.to_bytes(4, "big")

        sig = b"\x89PNG\r\n\x1a\n"
        ihdr = chunk(b"IHDR", struct_pack_ihdr(width, height))
        # 单色 RGB
        raw = b""
        for _ in range(height):
            raw += b"\x00" + b"\x80\x80\x80" * width
        idat = chunk(b"IDAT", zlib.compress(raw))
        iend = chunk(b"IEND", b"")
        return sig + ihdr + idat + iend


def struct_pack_ihdr(width: int, height: int) -> bytes:
    """IHDR 字段打包（13 字节）"""
    return (
        width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + bytes([8, 2, 0, 0, 0])  # bit_depth=8, color_type=2(RGB), compression=0, filter=0, interlace=0
    )


# ════════════════════════════════════════════════════════════════
# 工厂函数
# ════════════════════════════════════════════════════════════════

def get_provider(name: str = "auto") -> ImageProvider:
    """
    根据 name 构造 provider。
    "auto" 优先 DashScope（如果有 API key），否则 DryRun。
    """
    if name == "auto":
        if os.environ.get("DASHSCOPE_API_KEY"):
            return DashScopeProvider()
        return DryRunProvider()
    if name == "dashscope":
        return DashScopeProvider()
    if name == "dry-run":
        return DryRunProvider()
    raise ValueError(f"未知 provider：{name}")


if __name__ == "__main__":
    # 自检
    p = get_provider("auto")
    print(f"Provider: {p.name}, model={p.model}, cost=RMB{p.cost_per_call}")
    r = p.generate("test prompt", "C01_TEST")
    print(f"Result: success={r.success}, cost=RMB{r.cost_yuan:.2f}, "
          f"duration={r.duration_seconds:.2f}s, local={r.local_path}")
