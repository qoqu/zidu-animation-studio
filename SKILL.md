---
name: zidu-animation-studio
description: 漫剧制作· AI动画生产· 动漫短剧工业化流程。涵盖立项评估（成本估算/模型审计/风格锚点锁定）、小说改编剧本、角色身份板、场景母图、故事板、Prompt 编译（含动作难度分级）、可生产性审查、Provider Gate、分阶段图像视频生成（试生成+批量反馈闭环）、资产版本管理、Review 审查、交付打包、跨集资产继承、一键跑全链（orchestrator 9 步流程）。当用户要求制作漫剧、做AI动画、开动画项目、跑漫剧流程、生产动画内容、启动动画项目、复制已有剧集、或用 orchestrator 跑全流程时使用。支持从网文小说自动改编为漫剧剧本，含男女频节奏适配方案。强制铁律：每一小环节完成后必须执行 SOP 自检 + 规则库调阅 + 交互确认三件套，需确认时必须贴出文件地址。项目原名 zidu-animation-studio（自渡动画工作室）。
---

# 自渡动画工作室 (Zidu Animation Studio)

Use this skill to run a controlled AI comic-drama production workflow. Keep all paid, external, upload, publish, image generation, and video generation actions blocked until the user explicitly approves them.

## Start

Read these files first:

- `AGENTS.md` for execution rules.
- `WORKFLOW.md` for staged production — contains the interaction contract (what to present, what user decides, what gets written, gate conditions).
- `QUICKSTART.md` for commands.

If the user provides a novel/text for adaptation, read `references/market-rules.md` first for market compliance, then `references/novel-adaptation-rules.md` for adaptation methodology before Stage 0.

### PowerShell 必设

首次使用前：PowerShell 默认 GBK 编码导致脚本 stdout 中文乱码。一次性设置：

```powershell
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
chcp 65001 | Out-Null
```

保存到 profile 永久生效：`notepad $PROFILE`，把上面三行加进去。脚本内部已设 `sys.stdout.reconfigure(encoding='utf-8')`，但 PowerShell 的 `$OutputEncoding` 是独立的，必须 shell 端设。

### Stage 1 初评（原 Stage -1，v4.0.19 合并）

项目初始化时完成初评，不阻塞生产流程。评估结论写入 project_spec.json 供 Stage 12 数据复盘回照：
1. **成本估算** — estimate generation costs, write to project_spec.budget
2. **模型能力审计** — benchmark candidate models, select optimal one
3. **角色一致性路线选择** — i2i vs prompt_based
4. **风格锚点定义与锁定** — user locks visual style via test shots（v4.0.31 起：基底锁定已前移至 Stage 0.0；本项只做 test shot 验证 + 风格锚点最终 lock，不再二次选基底）
5. **市场竞争评估** — genre, platform, audience, risk checklist
6. **原有评估** — compliance, platform fit, target audience, risks

> **v4.0.31 变更**：原 Stage 1 第 7 门禁「美术基底锁定」**前移至 Stage 0.0 预检阶段**（与频段、调性同级作为交互阻塞项第 6 项）。
> Stage 1 第 4 项 style_baseline_locked 降级为二次自检（默认通过）。详见下面「### 美术基底锁定」整段。

### 美术基底锁定（v4.0.22 新增；v4.0.31 前移至 Stage 0.0）— 跨模型/跨 prompt 画风统一治本

从 13 套标准美术基底中选 1 套（详细定义见 `prompts/_style_baselines/style_baselines.json`），写 `project_spec.json.style_baseline = "<baseline_id>"`。

**6 大类 + 13 套基底速查**：
- 日系 TV 动画：anime_tv_standard（标准赛璐璐） / anime_tv_ghibli（吉卜力剧场）
- 少年Jump / 少女漫画：shonen_jump / shojo_romance
- 韩式薄涂 / 厚涂：korean_modern / korean_painterly
- 国风 2D / 水墨：guofeng_2d / guofeng_ink
- 复古 OVA / 电影写实：retro_ova / cinematic_realistic
- 扁平插漫 / Q版：flat_illustration / q版_chibi
- **古装写实**：realistic_costume_drama（古装剧真人摄影级写实国风基底，yujian_yihuafei 已选）

**为什么必需**：跨模型/跨 prompt 画风分裂是漫剧生产的主要沉没成本来源（yujian_yihuafei v002-v006 4+ 小时试错/¥8.40 沉没）。立项时锁定基底 = 跨 Stage 跨资产跨 prompt 风格天然对齐。

**v4.0.31 流程位置**：
- **Stage 0.0 预检阶段**（**阻塞门禁第 6 项**）：用户与频段、调性同时确认基底，写入 `project_spec.json.style_baseline`
- Stage 1 第 4 项降级为**二次自检**（默认通过，引用 Stage 0.0 已选字段）
- 切基底：警告级，可由 user override 但需记录理由

**Stage 0.0 基底门禁触发**：
```bash
python scripts/check_stage0_readiness.py <novel_path> --project <project_dir>
# 输出示例：[FAIL] 基底确认: style_baseline 未填，请用 `python scripts/style_baseline.py list` 看 13 套并选 1 套
```

**Stage 1 二次自检**（默认通过）：
```bash
python -c "from scripts.stage0_rules import style_baseline_gate_check; print(style_baseline_gate_check(project_spec))"
# 输出示例：{'pass': True, 'baseline': 'cinematic_realistic', 'reason': None}
```

**CLI 工具**（`scripts/style_baseline.py`）：
- `python scripts/style_baseline.py list` — 列出 13 套
- `python scripts/style_baseline.py show <baseline_id>` — 看某套详情
- `python scripts/style_baseline.py validate --project <path>` — 自检项目所有 prompt 是否含所选基底
- `python scripts/style_baseline.py apply --project <path> --baseline <id> --file <path>` — 注入基底到指定文件

花钱的项（模型审计 test shot、风格锚点 test shot）可延后到出图前再执行。初评不是门禁，是帮定位的雷达。

### v4.0.32 — 基底注入修复（3 模板+4 脚本+LLM 抽维度）

v4.0.31 把基底锁定前移至 Stage 0.0，但 Stage 3 母图生成的 3 个 prompt 模板**没有真正消费基底**。v4.0.32 治本：

- **3 模板末尾加 6 占位符**（由 `load_style_baseline_kwargs()` 注入）：
  - `character_identity_sheet.md` 第十阶段末尾
  - `scene_key_visual.md` 第九段末尾
  - `prop_key_visual.md` 新段末尾
  - 占位符：`{style_prefix}` `{scene_supplement}` `{style_suffix}` `{global_suffix}` `{style_negative}` `{global_negative_anti_conflict}`
- **3 模板修真硬编码 → 变量化**：
  - 修真题材 → `{genre}` 变量（女频现代豪门/言情不再硬约束）
  - "做序号和文字简单标注" → "仅用数字 1-6 做无文字编号"（治 qwen-image-max 中文乱码/编号跳号）
- **4 脚本加 `load_style_baseline_kwargs()` 调用**（`scripts/compile_common.py` 暴露接口，3 个 compile 脚本消费）：
  - `compile_character_prompts.py`
  - `compile_scene_prompts.py`
  - `compile_prop_prompts.py`
  - 每个脚本把 6 个 kwargs 传给 `fill_template`
- **prop 模板 LLM 抽维度**：`compile_prop_prompts.py` 新增 `_extract_prop_dimensions_llm()`（用 `qwen3.7-plus` 从外观抽 4 维度：材质/造型/锚点/环境），治"prop 模板简陋"根因（`source.md` 关键道具描述少 + `_extract_prop_dimensions` keyword 字典匹配失败全空）
- **治本成果**：P01 荷包（精致刺绣荷包 + 朱红锦缎 + 金线刺绣 + 蝴蝶刺绣 + 盘扣 + 流苏 + 玛瑙挂坠）
- **未解根因（迁 v5.0 治本）**：
  - P03 茶杯：qwen-image-plus 强叙事模型把"红花/下毒"画成"血+药丸"
  - S01 场景：qwen-image-plus 强叙事模型"丰富"全景图（加血+人物+文字）
- **v4 停更声明**：v4.0.32 是 v4 最后一个修复版本。后续 prompt 治本/场景图根因问题迁到 v5.0（无限画布节点编辑器，在 `v5-init` 分支起步）。

### 剧本生成子模块（独立运行）

If the user only needs script generation, not video production:

```powershell
python scripts\script_module.py --novel <path> --output <dir> --episodes 80
```

This sub-module will:
1. Analyze novel market and genre
2. Plan episode structure
3. Generate first episode template
4. Optional: run visual check

Output directory structure:
```
script_output/
├── analysis_report.md      # market analysis report
├── character_profiles.md   # character profiles
├── episode_plan.md         # episode plan
├── project_schedule.md     # project schedule
└── episodes/
    └── 第01集.md           # first episode script template
```

### 完整漫剧项目

Create a project with:

```powershell
python scripts\init_project.py --slug <slug> --title "<title>"
```

Validate with:

```powershell
python scripts\validate_project.py projects\<slug>
```

### 跨集继承 (v1.1.4+)

如果需要从一个已有剧集复制参考资产到新剧集（推荐用于系列剧/多集项目）：

```powershell
python scripts\spec_generator.py --from <源项目> --slug <新项目> --inherit C01 --inherit S01
```

会复制源项目的指定资产 + 调整 spec 字段到新项目，inherit 资产自动设为 `auto_approved=true`。

### 一键跑全链 (v1.1.4+ 推荐)

项目结构齐全后，可一条命令跑全链（validate → inherit → manifest → 5类prompt → gate → unlock → 生成图 → 复检 → 报告）：

```powershell
python scripts\orchestrator.py projects\<slug>
```

可选参数：
- `--only-steps 1,2,3` 只跑前 3 步
- `--start-step 4` 从第 4 步开始
- `--keep-going` 遇错继续（默认停）
- `--no-generate` 跳过 Step 7（不出图）
- `--dry-run` 只看不会改

## Core Rules

### 🔴 铁律：小环节验证门禁（v4.0.1+）

**每一个小环节完成后（含每一步、每一批、每一文件、每一镜头、每一脚本、每一阶段、**以及 stage0.0 → stage0.1a 这种细粒度子环节**），必须按以下三问逐项验证，不通过不许进下一环节：**

1. **本环节 SOP 完全执行到位了吗？** — 对照 `WORKFLOW.md` 当前阶段的全部子步骤、check 脚本、门禁项，逐一勾对。漏一项视为本环节未完。
2. **规则库完全调用了吗？** — 该环节涉及的所有 `references/*.md` / `scripts/stage0_rules.py` / `beat_tags.py` / `check_*.py` / `prompts/*` 必须主动读并引用结论。规则库覆盖该问题就引用规则库结论，不覆盖才自己判断并显式声明「规则库未覆盖」。
3. **是否需要交互确认？** — 三类情况必须停下来等用户拍板：
   - 涉及风格/方向/取舍等不可逆决策
   - 涉及付费 API 调用 / 资产发布 / 跨集继承
   - 门禁 FAIL 或 WARN 项的处理方式
4. **如果需要交互确认，必须贴出文件地址方便查看。** — 任何「请确认」「请拍板」「请看」必须附带：① 完整文件绝对路径 ② 关键行号或章节锚点 ③ 用 1-2 句话指明要确认什么。不贴路径不算交互确认。

**自检模板（每环节结束用，粒度：stage0.0→stage0.1a 这种细子环节）：**
```
[环节名] 完成自检
✅/❌ SOP 全部子步骤执行（漏：XXX）
✅/❌ 规则库全部调用（漏：XXX）
✅/❌ 交互确认需要/不需要
   → 需要：贴文件地址 + 锚点 + 确认问题
   → 不需要：理由（数据已齐 / 规则库已盖 / 默认值）
```

**粒度要求**：一个 stage 可能拆成多个子环节（stage0.0/0.1a/0.1b/0.2/0.3/0.4/0.5）。每个子环节完成都要走自检，不是一整个 stage 走一次。

**铁律衍生：成功生成图片后必须记录参数 (v4.0.1+)**。任何调用百炼模型生成图片/视频成功后，必须把以下参数写入 `<project>/output/_generation_log.jsonl` (JSONL 格式，每行一条记录)：
  - `timestamp`：ISO8601
  - `stage`：项目阶段标签 (e.g. "stage7_batch_shot")
  - `asset_id`：生成对象
  - `model`：模型名（必须从 `common.BailianModels` 已验证清单中选）
  - `params`：完整参数对象 (prompt, size, n, seed, any style/quality knobs)
  - `output_path`：生成文件路径
  - `cost_estimate_yuan`：预估费用 (元)
  - `latency_ms`：调用耗时
  - `result_status`：`success` / `failed` / `partial`

铁律原因：不记录参数 = 不可复现。接下重画 / 调 prompt / A/B 对比时无数据可查。

**违反此铁律算事故。** 不是"差不多就行"的事。

---

- Do not invent characters, scenes, props, symbols, text, weapons, or effects outside `source/source.md` and `ctl/asset_manifest.json`.
- Use `PROJECT_TEMPLATE/` for new projects.
- Use `prompts/` templates only after reading project source and asset constraints.
- Run Prompt Gate before provider use.
- Run Provider Gate before generation.
- Register asset versions immediately after importing or generating assets.
- Only `approved` assets can enter downstream work.
- Treat `needs_user_review` as blocked until the user confirms.
- **Stage 7 分阶段生产**：先试生成（1镜）→ review → 批量（每批≤5镜）→ review，不跳过。
- **Stage -1 四项门禁**：成本估算、模型审计、风格锚点锁定、原有评估，缺一不可。
- **可生产性审查**：剧本完成后逐镜检查动作难度等级（✅/⚠️/❌），❌等级动作必须改剧本，不通过不进故事板。
- **视频生成 (v1.1.8+)**：用 `video_provider` (wan2.6/2.7) + `stage8_video_batch` 跑 i2v，HTTP 直调 video-synthesis 端点，必传 OssResourceResolve header，6 视频约 ¥4.20 / 5min。
- **跨集继承 (v1.1.4+)**：用 `spec_generator --from <源> --inherit KEY` 复制参考资产到新剧集，inherit 资产自动 `auto_approved=true`，避免从零开始。
- **一键跑全链 (v1.1.4+)**：项目齐全后用 `orchestrator <项目>` 一条命令跑 10 步（含 Step 8 视频），验证 + 资产生成一次完成，错误熔断默认 `stop on first failure`。
- **子流程选择**：完整项目走 Stage 0-12；只有 spec/asset 调整走 spec_generator；全链自动化走 orchestrator；单步调试走单脚本。
- **Stage 0 三层门禁 (v4.0+)**：硬门禁 5 条（开篇视觉奇观 / 结尾悬念钩子 / 主角反差人设 / 打脸循环 / 反转组）缺一 FAIL；WARN 级别视觉可拍性校验；数量指标降为参考值。
- **情绪节拍标签 (v4.0+)**：`[beat:标签名]` 插入剧本标注关键节奏点，check 脚本自动检测。
- **小说→资产桥接 (v4.0+)**：`novel_to_source.py` 从小说原文提取角色/场景/道具写入 source.md，Layer 2 支撑。
- **SOP 可视化 (v4.0+)**：`compile_sop_html.py —serve —watch` 生成交互式流水线 HTML，监听 WORKFLOW.md 变化自动刷新。

## Resources

- `schemas/`: JSON schemas for project state, provider gate, reviews, storyboard, and assets.
- `scripts/`: local dry-run scripts for initialization, validation, asset registration, prompt checking, provider checking, package manifests, **spec generation (spec_generator)**, **asset inheritance (inherit_assets)**, **end-to-end orchestration (orchestrator)**, **novel_to_source (novel→asset bridge)**, **compile_sop_html (SOP visualization)**.
- `references/`: concise reusable production notes (script format standard, market rules, industrial gates, common pitfalls, frequency adaptation guide).
- `examples/demo_ep01/`: minimal working demo.
- `docs/script-format-standard.md`: updated with beat tags and three-layer pipeline.


---

## 版本

- **v4.0.8** — Stage 0 伪需求硬约束降级 B 方案：9 条规则统一参考值（不分档）+ 5 档时长档位元信息；check_0_2_to_0_3.py 4 visual FAIL→WARN + 6 reference 全 INFO
- **v4.0.7** — character_profiles.md n-gram 碎片治本：adapt_novel.py 白名单过滤（+91 行）+ 6 真名恢复（4 前缀匹配 + 2 强制注入）+ 富化归 design 阶段
- **v4.0.6** — Stage 0.2 全集骨架生成器（gen_episode_plan.py 12.4KB/219 行）+ 5 决策（时长 90s/120s、钩子选 1、集数 5 软约束、首集"只埋钩子不打脸"、adapt_novel 长人名修复）
- **v4.0.5** — Stage 0 SOP 修订（adapt_novel.py 长人名提取修复 + check_0_1_to_0_2.py GBK stdout 保护 + check_stage0_readiness.py 表格行匹配/调性多字段/主技法 fallback/readiness_threshold + sop_pipeline.html 时间戳）+ 5 文档同步 v4.0.0 → v4.0.5
- **v4.0.4** — novel_to_source 缓存层（_assets_cache.json）+ 名称模糊匹配（阈值 0.75）+ story 提取模式（call_llm_for_story）
- **v4.0.16** — 修真支持层：题材自动分类器（scripts/genre_classifier.py 不调 LLM 纯关键词统计）+ EP04-05 修真覆盖稳定性验证（修真覆盖 76/72/60/64/64% 平均 67.2%）
- **v4.0.15** — 修真 FALLBACK 5→20 句 + 修真 positive 词表 237→303 词（源小说反推 66 词：景物+地点+器物+状态+人物，不含动作词）；修真覆盖 76/72/60% 平均 69% 超 v4.0.12b 17 个百分点
- **v4.0.14** — 题材自适应空镜过滤治本：rules/genre_lexicon.json (5.8KB 5题材词表骨架) + scripts/genre_lexicon.py (2.6KB 三接口)；修真正负修真场景词显式收录"神识/识海/元神/丹田/本命法宝"；PSYCH 误杀修真场景从机制上消除
- **v4.0.3** — novel_to_source 默认模型切 qwen3.7-plus（qwen3.5 系列 403 free tier 耗尽）；17 资产定义写入 source.md；write_source_md 按节合并
- **v4.0.2** — BailianModels 模型清单（28 image+29 chat）入库 common.py；默认 qwen3.5-flash；生成参数记录铁律
- **v4.0.1** — SKILL.md 铁律：每小环节 SOP 自检 + 规则库调阅 + 交互确认（必须贴文件地址）；生成参数记录日志（_generation_log.jsonl）
- **v4.0.0** — 三层资产管线（novel_to_source.py）+ SOP 可视化（compile_sop_html.py）+ Stage 0 beat 标签体系/硬门禁重构
- **v3.2.2** — stage0_rules.py 规则集中化 + beat_tags.py + 10 处硬编码迁移
- **v1.1.10** — GBK 治本
- **v1.1.9** — State Machine + 命名对齐
- **v1.1.8** — 视频链路落地

完整历史见 [README.md](./README.md#版本) `## 版本` 章节。

## 参考文档

- `docs/STATE_MACHINE.md` — 工作流状态机（4 状态 + 转换规则 + 失败重试路径）
- `docs/wan26-2-7-i2v-params.md` — 视频生成参数（wan2.6/2.7 双方案 + 9 失败路径记录）
- `docs/paywall-integration.md` — 付费墙集成参考
