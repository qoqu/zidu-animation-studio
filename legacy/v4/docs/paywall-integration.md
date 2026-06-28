# 付费集判定体系整合 (2026-06-12)

## 目标
付费集(paywall)判定由设计文件驱动，校验引擎自动接入镜数放宽和钩子强校验。

## 判定逻辑

**唯一主条件：设计文件显式标记**

付费集判定只依赖 `design` 文件的一个字段：
- `has_paywall: true` — 该集标记为付费集

辅助放宽条件（不单独触发付费，但参与镜数放宽）：
- `exception_eps: ["01"]` — 约束 JSON 中的例外集编号列表，获得镜数放宽（不改变付费状态）
- `has_big_moment: true` — 重大剧情转折，可由设计文件标记（不触发付费）
- `is_act_boundary: true` — 幕间分界点（显式标记，不盲判 act 字段）

**不再使用**（已移除）：
- ~~position_gate~~ — 不再根据集数自动判定
- ~~free_episode_count / first_paywall_ep~~ — 不再硬编码

## 镜数规则

| 集类型 | 目标镜数 | 上限 |
|--------|---------|------|
| 常规集 | 18-30 | 30 |
| 开场集(EP01) | 20-38 | 38 |
| 付费集 | 20-38 | 38 |
| 绝对硬顶 | - | 40 |

镜数放宽条件：`付费集(design.has_paywall)` OR `例外集(exception_eps)`

## 变更文件

1. **rules/episode_constraints.json** — `paywall_rules` 节：`hook_gate` / `big_moment_gate` / `act_boundary_gate` 作为辅助信息；`exception_eps` 列出例外集编号。
2. **scripts/common.py** — `is_paywall_episode()` 公用函数：检查 design.has_paywall / has_big_moment / is_act_boundary。
3. **scripts/check_episode.py** — `check_structure()` 镜数放宽：付费集 OR exception_eps 命中 → 放宽至38镜。`ReportBuilder` 新增付费集报告节[0/6]。
4. **designs/epXX_design.json** — 各集设计文件中标注 `has_paywall`。

## 使用方式

设定某集为付费集：
```json
// ep06_design.json
{
  "has_paywall": true,
  "has_big_moment": true
}
```

运行校验时自动生效：
```bash
python check_episode.py 第06集.md --design-dir designs/
```

## 验证方法

```bash
# 批量校验所有10集
python check_episode.py episodes/ --scan --design-dir designs/

# 单集校验
python check_episode.py 第06集.md --design-dir designs/
```

校验结果中 [0/6] 节显示付费集判定状态。
