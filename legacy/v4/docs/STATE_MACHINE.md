# 状态机（State Machine）

**编制时间**：2026-06-17
**适用版本**：v1.1.8+
**对应方案**：v2.0 Phase 3.4

> **本文件作用**：把 Stage 0-12 的所有状态转移、门禁、写入操作文档化，使整个流程可查、可中断、可恢复。
>
> **配套代码**：
> - `scripts/orchestrator.py`：状态机驱动（9 步 + Step 8 视频 → 共 10 步）
> - `examples/<slug>/ctl/pipeline_state.json`：状态单一事实源

---

## 一、状态总览

```
                    [project_dir 路径]
                          │
                          ▼
                STAGE_NONE (无)
                          │
                          ▼
              STAGE_0_PASSED (剧本通过)
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                 ▼
   STAGE_2_PASSED    STAGE_3_PASSED    STAGE_7_PASSED
   (manifest)        (母图)            (图批跑)
        │                 │                 │
        ▼                 ▼                 ▼
   STAGE_3_PASSED    STAGE_4_PASSED    STAGE_8_PASSED
                     (storyboard)      (视频批跑)
                          │
                          ▼
                   STAGE_5_PASSED
                   (shot prompts)
                          │
                          ▼
                   STAGE_7_PASSED
                          │
                          ▼
                   STAGE_8_PASSED
                          │
                          ▼
                   STAGE_9_PACKAGED
                          │
                          ▼
                   DONE
```

---

## 二、orchestrator 10 步详解

| Step | 名称 | 脚本 | 状态转换 | 门禁 |
|------|------|------|----------|------|
| 1 | validate_project | `validate_project.py` | NONE → STAGE_-1 | spec.json 合法 + 项目目录结构 |
| 2 | inherit_assets | `inherit_assets.py` | STAGE_-1 → STAGE_1 | source project 存在 + asset_id 列表 |
| 3 | compile_manifest | `compile_asset_manifest.py` | STAGE_1 → STAGE_2 | source.md 存在 + 解析成功 |
| 4 | compile_prompts | 5 个 compile_*_prompts.py | STAGE_2 → STAGE_4 | manifest 完整 + 模板 OK |
| 5 | prompt_gate | `prompt_gate_check.py` | STAGE_4 → STAGE_5 | 所有 prompt 文件 合法 |
| 6 | unlock_provider | `unlock_provider_gate.py` | STAGE_5 → STAGE_6 | 用户授权 + 成本确认 |
| 7 | stage7_batch_run | `stage7_batch_run.py` | STAGE_6 → STAGE_7 | breaker 通过 + provider 配额 |
| 8 | stage8_video_batch | `stage8_video_batch.py` | STAGE_7 → STAGE_8 | SHOT 图 approved + video provider |
| 9 | revalidate | `validate_project.py` | STAGE_8 → STAGE_9 | 终检 |
| 10 | report | (内置) | STAGE_9 → DONE | 报告生成 |

---

## 三、状态字段（pipeline_state.json）

```json
{
  "current_stage": "stage_8_video_generated",
  "stage_0_script": { "status": "passed", "completed_at": "..." },
  "stage_2_manifest": { "status": "passed", "asset_count": 13 },
  "stage_4_storyboard": { "status": "passed", "panel_count": 6 },
  "stage_5_prompts": { "status": "passed", "shot_count": 6 },
  "stage_7_image_batch": {
    "status": "passed",
    "total": 6,
    "succeeded": 6,
    "failed": 0,
    "cost_rmb": 3.80
  },
  "stage_8_video_batch": {
    "status": "passed",
    "total": 6,
    "succeeded": 6,
    "failed": 0,
    "cost_rmb": 4.20
  }
}
```

---

## 四、阻塞条件

| 阻塞 | 原因 | 解决 |
|------|------|------|
| Step 1 阻塞 | spec 字段缺失 / schema 不匹配 | 修 project_spec.json |
| Step 2 阻塞 | source project 不存在 | 跑 source 项目到 stage_2 |
| Step 3 阻塞 | source.md 解析失败 | 修 source.md 结构 |
| Step 4 阻塞 | 模板缺失 / 资产 ID 冲突 | 重新跑 compile_asset_manifest |
| Step 5 阻塞 | prompt 超 100 字 / 缺字段 | 人工调整 prompt |
| Step 6 阻塞 | provider_gate 未解锁 | 跑 `unlock_provider_gate.py` |
| Step 7 阻塞 | breaker 触发 / 限流 | 调 prompt / 换 key / 换模型 |
| Step 8 阻塞 | wan2.6 限流 / OSS 私读 400 | 换 wan2.7 / 加 OssResourceResolve header |
| Step 9 阻塞 | 终检失败 | 回到对应 stage 修 |

---

## 五、可恢复性

### 5.1 中断恢复

`pipeline_state.json` 记录 `current_stage` 和各 stage 状态。中断后重跑 `orchestrator.py` 会从 `current_stage` 继续。

```powershell
# 完整跑（从 current_stage 开始）
python scripts\orchestrator.py examples\demo_ep01

# 强制从头跑
python scripts\orchestrator.py examples\demo_ep01 --from-stage 1

# 跳到特定步
python scripts\orchestrator.py examples\demo_ep01 --start-step 7
```

### 5.2 状态回退

如需回退到上一 stage：

1. 手动改 `pipeline_state.json` 的 `current_stage`
2. 重跑 orchestrator

⚠️ **警告**：回退后下游 stage 状态需重做（资产版本号重置等）

### 5.3 强制继续

遇错时默认 `stop on first failure`，可用 `--keep-going` 强制继续：

```powershell
python scripts\orchestrator.py examples\demo_ep01 --keep-going
```

---

## 六、并发与互斥

| 资源 | 并发策略 |
|------|----------|
| 同项目多 orchestrator | 互斥（pipeline_state.json 锁） |
| 多项目并行 | 允许（每个项目独立 state） |
| provider API 配额 | breaker 串行控制 |
| OSS 上传 | SDK 自带去重 |

---

## 七、审计日志

每次 stage 转换写 `memory/YYYY-MM-DD.md`（项目级）+ CHANGELOG.md（项目级，根目录）：

- stage 转换时间
- 输入参数
- 输出统计
- 失败原因（如有）
- 成本累计

---

## 八、相关文档

- `WORKFLOW.md`：Stage 详细说明 + 交互合约
- `docs/wan26-2-7-i2v-params.md`：视频生成参数
- `CHANGELOG.md`：版本历史
- `完善方案_v2.0_2026-06-16.md`：原始方案

---

**v1.1.8 状态机文档完成时间**：2026-06-17 13:35
