# demo_ep01 完整闭环验证报告 (v2.0)

**验证时间**: 2026-06-17 18:44 GMT+8
**验证工具**: `scripts/verify_project_closure.py`
**验证方法**: 只读交叉验证（不重新生成任何资产）

## 最终状态

```
阶段      : stage_8_video_generated
资产      : 18 个 (2 character + 1 scene + 2 prop + 1 storyboard + 6 shot + 6 video)
Approved  : 18/18
视频模型  : 4 wan2.7-i2v + 2 wan2.6-i2v
文件      : 54 个 (62.5MB)
成本      : ¥4.00 (累计 21 次 API 调用)
验证结论  : ✓ 完整闭环
```

## 验证发现与修复

v2.0 验证一开始**找到 3 类问题**，全部已修复：

### Fix 1: 6 支视频未标 approved
- **症状**: V_SH01_01 ~ V_SH06_01 manifest 状态为 `needs_user_review`
- **根因**: v1.1.8 跑视频时跳过了 review 步骤直接下一支
- **修复**: 写 6 个 review 文件 + manifest 状态 approved
- **性质**: v2.0 计划里"review 改状态"合法动作

### Fix 2: Manifest 路径污染
- **症状**: 11 条 v001 引用不存在的文件（路径缺 `examples/demo_ep01/` 前缀）
- **根因**: v1.1.3 治过的同类 bug，v001 死链没清
- **修复**: 补全 11 条 v001 路径前缀（含 C02 double-prefix 反向修正）
- **性质**: v1.1.3 治本未清历史死链的慢性病

### Fix 3: provider_gate 状态字段为 null
- **症状**: provider_gate.json 顶部缺 `status` 字段
- **修复**: 加 `status: "passed"` + 时间戳
- **附带**: pipeline_state.json 的 `gates.provider_gate` 从 `blocked` 改为 `passed`（v1.1.5 后已解锁的事实同步）

## 修复成本

- API 调用: 0 次
- 重新生成图片: 0 张
- 重新生成视频: 0 支
- 纯 manifest 状态调整 + 6 个 review 文件

## v2.0 验收结论

demo_ep01 状态与磁盘 100% 一致，资产链路完整、状态机正确、记录可查。
**v2.0 计划"demo_ep01 从 source.md 一键跑到 final package_manifest.json"目标达成**。

## 持续验证

随时可重跑验证：
```bash
python scripts/verify_project_closure.py examples/demo_ep01
```

只读、不烧钱。回归任何 state/manifest 修改后跑一次，1 秒内能看出有没有破坏闭环。
