# AGENTS.md

本文件是 Agent 的执行规则。处理本目录内任何项目时，优先遵守本文件。

## 工作边界

- 本包不依赖 Hermes、本机 Obsidian、个人资料库路径或私有环境。
- 不要硬编码 `E:\MyBrain`、`C:\Users\Administrator`、API key、token、cookie、连接字符串。
- 不要默认调用付费 API。任何出图、出视频、上传、发布、计费动作前必须先得到用户确认。
- 默认使用 dry-run、schema 验证、文件检查和人工 Gate。

## 项目位置

- 新项目默认创建在 `C:\Users\qoqu\zidu-animation/<slug>/`。
- 示例项目在 `examples/`。
- `PROJECT_TEMPLATE/` 只作为模板，不直接写入具体项目内容。
- 参考资料写入 `references/`，不要和项目交付物混放。

## 执行顺序

按 `WORKFLOW.md` 的 Stage 执行：

1. **Stage -1 立项评估**（四项门禁：成本估算 → 模型审计 → 风格锚点锁定 → 原有评估）
   - 三层管线总图：Layer 1 剧情线（小说→剧本→分镜 via adapt_novel）、Layer 2 资产定义线（小说→资产定义 via novel_to_source）、Layer 3 生产过滤线（剧本→compile_asset_manifest）
2. **Stage 0 故事与剧本整理**（剧本写作 → 情绪节拍标签 → 5 条硬门禁 → 视觉化检查 → 可生产性审查）
   - 使用 `[beat:标签名]` 标记关键节奏点（开篇爆点/打脸循环/反转组/悬念钩子）
   - 先跑 `check_0_1_to_0_2.py` / `check_0_2_to_0_3.py` / `check_core_conflicts.py` 等 5 个 check 脚本
3. **Stage 0.5 小说→资产定义**（v4.0+）：`novel_to_source.py` 从原文提取角色/场景/道具写入 source/source.md，发生在剧本定稿之后、项目初始化之前
4. **Stage 1 项目初始化**
5. **Stage 2 资产清单**
6. **Stage 3 角色母图 / 身份板 Gate**
7. **Stage 3.5 场景母图 / 关键视觉 Gate**
8. **Stage 4 故事板 Gate**（含资产绑定检查）
9. **Stage 5 Prompt 编译**（含动作难度等级复查）
10. **Stage 6 Provider Gate**
11. **Stage 7 图像 / 视频生成**（试生成 → review → 批量分批，区分镜头类型选择首帧/首尾帧/两图拼接策略）
12. **Stage 8 Review / Asset Version Gate**
13. **Stage 9 交付打包**
14. **Stage 10 后期剪辑**（筛选粗剪 → 精剪转场 → 配乐 → 终版导出）
15. **Stage 11 Phase 3 治理层 (v1.1.3+)**：跨集继承 (`spec_generator --from`) + 一键跑全链 (`orchestrator` 9 步流程)

**子流程选择**：
- 完整项目走 Stage 0-10
- 只调整 spec/asset 复制走 `spec_generator`
- 全链自动化走 `orchestrator`（validate → inherit → manifest → 5类prompt → gate → unlock → 生成图 → 复检 → 报告）
- 单步调试走单脚本

不要跳过 Gate。没有通过 Gate，不进入下游。

## Prompt 规则

- 不凭空写 prompt。
- 写 prompt 前必须读取项目 `source/source.md`、`ctl/project_spec.json` 和相关模板。
- 角色、道具、场景只能使用剧本或资产表中明确存在的元素。
- 视频 prompt 默认短句，优先控制在 100 字以内。第一字段固定为景别（远景/全景/中景/近景/特写）。
- 中文题字、印章、字幕默认后期合成，不要求图像模型准确生成中文。

## 资产规则

- 所有进入下游的图片、视频、故事板、prompt 都必须登记 asset version。
- `approved` 资产才能进入下游。
- `needs_user_review` 必须等待用户确认。
- `rejected` / `deprecated` 资产不能进入下游。
- 自动质检通过不等于人工审批通过。
- **跨集继承 (v1.1.4+)**：`spec_generator --from <源> --inherit KEY` 复制的资产 entry 标 `auto_approved=true`，可直接进下游；但仍应在 review_dashboard 复核。
- **orchestrator (v1.1.4+)**：自动跑全链时，inherit_assets 是 Step 2 (在 compile_asset_manifest Step 3 之前)，避免 manifest 覆盖 inherit entry。

## 验证规则

- 写完 JSON 立即运行 `python scripts/validate_json.py <file>` 或 `python scripts/validate_project.py <project>`。
- 修改脚本后运行 `python -m py_compile scripts\*.py`。
- 修改 schema 后用 demo 项目跑验证。
- **spec_generator / inherit_assets / orchestrator 修改后必须跑 demo_ep04 端到端验证**（v1.1.5 验证基准）。
- 如果无法验证，必须说明原因和应该运行的命令。

## 文件修改规则

- 改动聚焦当前任务。
- 不删除用户已有项目文件，除非用户明确要求。
- 不把历史资料塞进主流程。稳定规则进 `WORKFLOW.md`。

## SOP 可视化 (v4.0+)

- `scripts/compile_sop_html.py`：将 WORKFLOW.md 对应数据编译为交互式 HTML 流水线
- 三种模式：纯生成 / HTTP 服务 (`--serve`) / 热重载 (`--serve --watch`)
- 零额外依赖（--watch 建议 watchdog），浏览器直接打开 sop_pipeline.html
- 数据以 Python dict 维护在脚本中（STAGES / SCRIPTS / REFERENCES 三个变量）

## 小说→资产桥接 (v4.0+)

- `scripts/novel_to_source.py`：读小说前 30000 字 → LLM 提取角色/场景/道具 → 写入 source/source.md 和 source/original_novel.md
- 支持 `--section characters/scenes/props/all` 参数
- 输出 JSON 格式资产定义，直接供 `compile_asset_manifest` 消费

## Stage 0 beat 标签 (v4.0+)

- `scripts/beat_tags.py`：4 组标签（开篇爆点/打脸循环/反转组/悬念钩子）
- 5 条硬门禁：剧本中不标记对应标签即 FAIL
- 标签写在剧本行级注释 `[beat:开篇视觉奇观]`

## v1.1.8 视频链路（Stage 12 / Step 8）



- **首选模型**：`wan2.6-i2v`（稳定），备用 `wan2.7-i2v`（限流时用）
- **调用方式**：HTTP 直调（SDK schema 不匹配）
- **必传 header**：`X-DashScope-Async: enable` + `X-DashScope-OssResourceResolve: enable`
- **OSS URL 格式**：`oss://{key}`（不要含 bucket/endpoint）
- **输出位置**：`examples/<slug>/assets/video/SH<NN>_<MM>/v001.mp4`
- **6 shot 端到端**：从 stage 0 → stage 8 video 全跑通，~5min，~¥4.20
- **完整参数**：见 `docs/wan26-2-7-i2v-params.md`

## 最终汇报


完成任务时说明：

- 改了什么
- 验证了什么
- 未验证内容和原因
- 触及的重要文件
- 后续风险或建议


---

## 版本

- **v4.0.32** — 基底注入修复（3 模板+4 脚本+LLM 抽维度）：3 模板末尾加 6 占位符 + 修真硬编码 → 变量化 + `load_style_baseline_kwargs()` 注入 6 kwargs + prop LLM 抽 4 维度（治"破麻袋"）。P01 荷包治本成功。**v4 停更声明**：后续问题迁 v5.0
- **v4.0.8** — Stage 0 伪需求硬约束降级 B 方案：9 条规则统一参考值（不分档）+ 5 档时长档位元信息；check_0_2_to_0_3.py 4 visual FAIL→WARN + 6 reference 全 INFO
- **v4.0.7** — character_profiles.md n-gram 碎片治本：adapt_novel.py 白名单过滤（+91 行）+ 6 真名恢复（4 前缀匹配 + 2 强制注入）+ 富化归 design 阶段
- **v4.0.6** — Stage 0.2 全集骨架生成器（gen_episode_plan.py 12.4KB/219 行）+ 5 决策（时长 90s/120s、钩子选 1、集数 5 软约束、首集"只埋钩子不打脸"、adapt_novel 长人名修复）
- **v4.0.5** — Stage 0 SOP 修订（adapt_novel.py 长人名提取修复 + 3 check 脚本优化 + 5 文档同步 v4.0.0 → v4.0.5）；Stage 编号修复（Stage 5 重复 5）
- **v4.0.4** — novel_to_source 缓存层（_assets_cache.json）+ 名称模糊匹配（阈值 0.75）+ story 提取模式
- **v4.0.16** — 题材自动分类器（不调 LLM 纯关键词统计）+ EP04-05 修真覆盖稳定性验证（平均 67.2%）
- **v4.0.15** — 修真 FALLBACK 5→20 句 + 修真 positive 词表 237→303 词（源小说反推 66 词不含动作词）
- **v4.0.14** — 题材自适应空镜过滤治本：rules/genre_lexicon.json + scripts/genre_lexicon.py；修真正负修真场景词显式收录
- **v4.0.3** — novel_to_source 默认模型切 qwen3.7-plus（qwen3.5 系列 403 free tier 耗尽）；17 资产定义写入 source.md
- **v4.0.2** — BailianModels 模型清单（28 image+29 chat）入库 common.py；默认 qwen3.5-flash；生成参数记录铁律
- **v4.0.1** — SKILL.md 铁律：每小环节 SOP 自检 + 规则库调阅 + 交互确认（必须贴文件地址）
- **v4.0.0** — 三层资产管线 + SOP 可视化 + Stage 0 beat 标签/硬门禁重构
- **v3.2.2** — stage0_rules.py 规则集中化
- **v1.1.10** — GBK 治本
- **v1.1.9** — State Machine + 命名对齐
- **v1.1.8** — 视频链路落地

完整历史见 [README.md](./README.md#版本) `## 版本` 章节。

## 参考文档

- `docs/STATE_MACHINE.md` — 工作流状态机（4 状态 + 转换规则 + 失败重试路径）
- `docs/wan26-2-7-i2v-params.md` — 视频生成参数（wan2.6/2.7 双方案 + 9 失败路径记录）
- `docs/paywall-integration.md` — 付费墙集成参考
- `docs/script-format-standard.md` — 剧本格式规范 + beat 标签说明
