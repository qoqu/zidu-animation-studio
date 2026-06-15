# CHANGELOG

## 1.1.1 — 2026-06-15

### [修复] 剧本生成管线 BUG
- script_module.py: run_plan_episodes 参数从 --analysis/--characters 改为 --project-root（匹配 plan_episodes.py 实际接口）
- script_module.py: episode_plan.md 返回路径从 source/ 改为项目根目录（匹配 plan_episodes.py 实际输出位置）
- script_module.py: 默认输出根目录改为 C:\\Users\\qoqu\\zidu-animation（与 init_project.py 一致）

### [维护清理]
- 删除 3 个临时调试脚本（_check2.py, _check_report.py, _fix_trunc.py）
- batch_fix.py: 消除硬编码路径和项目数据，改为参数化 + 外部 JSON 配置
- 统一命名：Animation-Studio → 自渡动画工作室 (zidu-animation-studio)

### [配置]
- Provider Gate: 新增 dashscope provider（qwen-image-plus-2026-01-09）
- provider_gate.schema.json: 扩展 model/endpoint 字段
- 默认项目路径: C:\\Users\\qoqu\\zidu-animation

## 1.1.0 — 2026-06-11

### [重大变更] 全流程交互合约标准化
- WORKFLOW.md 全面重写：12 个 Stage 统一按"我呈现 / 你决策 / 写入 / 门禁"四栏定义
- SKILL.md 重写：新增 stage -1 门禁描述、可生产性审查、i2i 路线、分阶段生成
- AGENTS.md 执行顺序列表更新：从 11 步扩展为 12 步，涵盖四项门禁和新增 Gate
- QUICKSTART.md 同步：增加交互合约快速参考表，分阶段生成流程说明

### [新增] project_spec schema 扩展
- schemas/project_spec.schema.json: 新增 style_anchor / budget / model_selection 对象校验
- PROJECT_TEMPLATE/ctl/project_spec.json: 新增对应默认字段
- validate_project.py 同步新增 style_anchor 校验逻辑

### [新增] 生产质量保障体系
- 剧本阶段新增"动作难度分级"（✅/⚠️/❌），❌等级必须改剧本避让
- 新增"可生产性审查"门禁（Stage 0.5），不通过不进故事板
- Stage 7 拆为试生成→review→批量分批（每批≤5镜），质量反馈闭环
- Stage -1 新增成本估算、模型审计、风格锚点锁定三项门禁

### [文档完善]
- references/common-pitfalls.md 重写：纳入模型能力适配、i2i 路线、成本估算等核心教训
- references/script-format-standard.md 更新：动作难度分级表、可生产性自检
- prompts/video_prompt_100char.md 更新：按动作难度选策略
- prompts/review_checklist.md 更新：可生产性审查项
- references/market-rules.md: 修复 7 项规则矛盾
- references/short-drama-industrial-gates.md: 剧本 Gate 增加可生产性子检查

### [维护清理]
- scripts/legacy/ 目录建立，5 个废弃脚本归档
- write_episode.py 自检清单更新（动作难度分级 + 可生产性检查）
- 错误路径、旧模型引用、过期数据全面清理

## 1.0.1 — 2026-06-11

- [修复] sync_from_scripts.py 集号提取：补充从文件名回退（第01集.md→01）
- [新增] fix_pronouns_v2.py：全面修复剧本代词歧义，覆盖所有行类型
- [修复] 第1-6集剧本中 176+ 处"她"/"他"代词全部替换为实名
- [修复] 多人场景（林晓琳/沈婉清/周颖同场）代词追踪的5处人工纠错
- [优化] 元数据重新同步（source.md/character_profiles/episode_plan/asset_manifest）

## 1.0.0 — 2026-06-08

- 建立 codex-manju-studio 初始版本。
- 增加项目模板、执行规则、主流程、schema、最小脚本和 demo 项目。
- 默认 dry-run，不包含任何密钥，不依赖 Hermes 路径。
