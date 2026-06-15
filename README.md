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

当前版本：1.1.1

本版本新增：
- Stage -1 四项门禁（成本估算/模型审计/风格锚点锁定/原有评估）
- 全流程交互合约标准化（WORKFLOW.md）
- project_spec schema 扩展（style_anchor/budget/model_selection 校验）
- SKILL.md/AGENTS.md/QUICKSTART.md 全量同步
- 可生产性审查、动作难度分级、分阶段生成列入主流程
