# 自渡动画工作室 (Zidu Animation Studio)

一套可被 OpenClaw Agent 直接读取执行的 AI 动画内容工业化生产工作流。

它的目标不是保存所有资料，而是让另一个用户复制整个目录后，可以按同一套规则完成漫剧/AI短剧生产。

## 快速开始

### 从小说自动改编

```powershell
python scripts\script_module.py --novel "我的小说.txt" --output my_project --episodes 80 --check
```

### 从已有剧本开始

```powershell
python scripts\init_project.py --slug my_drama_ep01 --title "我的漫剧第一集"
```

### 一键跑全链 (v1.1.4+)

```powershell
python scripts\orchestrator.py C:\path\to\my_project
```

9 步顺序: validate → inherit → manifest → 5类prompt → gate → unlock → 生成图 → 复检 → 报告。
支持 `--only-steps 1,2,3` / `--start-step 4` / `--keep-going` / `--no-generate` / `--dry-run`。

### 从已有剧集继承资产 (v1.1.4+)

```powershell
python scripts\spec_generator.py --from demo_ep01 --slug my_drama_ep02
```

复制参考资产 + 调整 spec 字段，避免从零开始。

先读：
- `QUICKSTART.md`：两种方式快速启动
- `WORKFLOW.md`：完整阶段说明（含每个Stage的交互合约——我呈现/你决策/写入/门禁）
- `AGENTS.md`：Agent 执行规则

## 核心特点

- **Stage -1 四道门禁**：成本估算→模型审计→风格锚点锁定→原有评估，缺一不可进 Stage 0
- **可生产性审查**：剧本完成后逐镜标记动作难度等级（✅/⚠️/❌），❌等级动作必须改剧本避让
- **角色一致性**：走图生图（i2i）路线，先出参考图，后续所有同角色生成基于此图
- **分阶段生成**：首镜试生成→review→分批（≤5镜/批）→逐批review，杜绝一次性全量翻车
- **交互合约驱动**：每个Stage定义标准四栏（我呈现/你决策/写入/门禁），执行过程无模糊地带
- **默认不调用付费 API**，不出图、不出视频、不上传、不发布，直到用户确认

## 设计原则

- 先故事，后资产。先 Gate，后生成。先单张验证，后批量。先人工审批，后进入下游。
- 所有进入下游的资产必须登记 asset version，通过 review 后才可进入下游。
- Prompt 不能凭空写，必须基于剧本、模板、参考资料和资产约束改写。
- 中文文字默认后期合成，不要求图像模型准确生成。

## 目录结构

```text
zidu-animation-studio/
  README.md
  AGENTS.md         Agent 执行规则
  SKILL.md          AI 入口描述（含全部门禁说明）
  QUICKSTART.md     快速启动指南
  WORKFLOW.md       主流程（交互合约版）
  用户手册.md        完整使用说明
  PROJECT_TEMPLATE/ 新项目模板（含 budget/model_selection/ style_anchor 字段）
  references/       创作规范、市场规则、常见坑点
  prompts/          prompt 模板
  schemas/          项目 JSON schema（含 project_spec, provider_gate 等）
  scripts/          脚本工具集
  examples/         demo 项目
  CHANGELOG.md      版本历史
```

## 版本

当前版本：1.1.9

### v1.1.2 (Phase 1/2 完整 + 角色一致性修复)
- Phase 1 编译层：6 个核心脚本（compile_common / compile_asset_manifest / compile_character / compile_scene / compile_storyboard / compile_shot / compile_prop / prompt_gate_check）
- Phase 2 执行层：image_provider + stage7_breaker + stage7_batch_run + review_dashboard
- 角色一致性：A+B 治本修复（source.md 结构化 + 4 维度独立变量抽取 + prompt 注入）
- 三重熔断：连续失败 / 单批失败率 / 绝对成本上限

### v1.1.3 (Phase 3 治理层起步)
- `scripts/spec_generator.py`：从已有项目复制 + 调整 spec，支持 `--from` / `--inherit`
- `schemas/project_spec.schema.json` 1.3.0：新增 `inherited_assets` 数组字段

### v1.1.4 (Phase 3 治理层 + 跨集继承)
- `scripts/orchestrator.py`：9 步端到端 runner（validate → inherit → manifest → 5类prompt → gate → unlock → 生成图 → 复检 → 报告）
- `scripts/inherit_assets.py`：跨集资产继承器（复制 image + prompt + 写 manifest entry）
- 修 4 个 bug（manifest 覆盖 inherit / spec_generator 找不到源项目 / schema 不认 'shot' / GBK 控制台崩）
- Windows GBK 控制台 UTF-8 stdout 保护（`sys.stdout.reconfigure(encoding="utf-8")` + `errors="replace"`）

### v1.1.5 (端到端闭环验证 + 编码修复)
- 4 个脚本 `¥` 字符 → `RMB`（stage7_batch_run / image_provider / stage7_breaker / stage7_trial_character）
- demo_ep05 端到端：9 步全跑含 Step 7 实际生成 8 张图，exit=0
- Phase 3 100% 完成（spec_generator + orchestrator + 跨集继承 + 端到端回归）

### v1.1.6 (docs 同步)
- README.md 同步 v1.1.5 状态
- 5 文档同步到 v1.1.5

### v1.1.7 (Phase 3 验证 + 文档全面同步)
- 端到端测试通过 (demo_ep01 跑 stage 0-8)
- 5 文档（SKILL / AGENTS / WORKFLOW / QUICKSTART / 用户手册）同步到 v1.1.5
- git commit 949fd35 + tag v1.1.7

### v1.1.8 (视频链路落地)
- 新增 `scripts/video_provider.py` + `scripts/stage8_video_batch.py`
- 新增 `docs/wan26-2-7-i2v-params.md`（wan2.6 + wan2.7 参数完整记录）
- orchestrator 加 Step 8 视频生成（9 步 → 10 步）
- 修复 wan2.6-i2v `OssResourceResolve` header（视频产物落地）
- `.gitignore` 拦 `examples/*/assets/video/` + `memory/` + `output/`
- 6 视频资产（SH01-SH06，混用 wan2.6/2.7，5s 720P 16:9）
- demo_ep01 端到端跑到 stage_8_video_generated

### v1.1.9 (State Machine + 命名对齐 + 6 视频闭环)
- 新增 `docs/STATE_MACHINE.md`（5943B，4 个状态 + 转换规则 + 失败重试路径）
- 命名对齐薄壳：`scripts/stage3_trial.py` + `scripts/stage7_trial.py`（统一 stage* 命名）
- A+C 选型：6 文档升级到 v1.1.8 状态（README/AGENTS/SKILL/WORKFLOW/QUICKSTART/用户手册）
- i2i 不恢复（wan2.6/2.7 i2v 路径已满足，治本意义小）
- 45 个临时脚本清理（GBK 审计 + 视频摸底）
- git commit 0895dba + tag v1.1.9

### v1.1.10 (GBK 治本)
- `scripts/common.py` 加 `setup_utf8_stdout()` 模块级副作用（强制 UTF-8 stdout）
- 36 个 `from scripts.common import` 脚本自动升级 UTF-8 保护
- 5 个本次会话临时脚本清理

详细历史见 `CHANGELOG.md`。

## 参考文档

- `docs/STATE_MACHINE.md` — 工作流状态机（4 状态 + 转换规则）
- `docs/wan26-2-7-i2v-params.md` — 视频生成参数完整记录（wan2.6/2.7 双方案 + 9 失败路径）

