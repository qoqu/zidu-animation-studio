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

当前版本：4.0.5

## SOP 可视化流水线

项目提供一个交互式 HTML 页面，可视化展示完整工作流（15 个 Stage / 43 个脚本 / 25 道门禁）：

```
sop_pipeline.html          # 浏览器直接打开，可视化的 SOP 流水线
scripts/compile_sop_html.py  # Python 生成器（数据集中维护，生成 HTML）
```

运行方式：

```powershell
# 纯生成：只更新 HTML 文件
python scripts\compile_sop_html.py

# HTTP 服务模式：浏览器访问 localhost:8080
python scripts\compile_sop_html.py --serve

# 热重载模式：修改 WORKFLOW.md 后浏览器自动刷新
python scripts\compile_sop_html.py --serve --watch
```

零额外依赖（--watch 建议 `pip install watchdog`）。数据以 Python dict 维护在脚本中，支持自动降级轮询。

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

### v2.0 (视频拼接 + 质检闭环)
- `scripts/stage9_video_concat.py`（FFmpeg concat demuxer 拼接多段视频为单文件）
- `scripts/stage10_quality_check.py`（SSIM + 黑帧检测 + 时长校验 + 分辨率检查）
- orchestrator 扩展至 12 个 step（含 Step 11 视频拼接 + Step 12 质检）
- 修复 v1.1.10 注入的 import bug（34 个脚本 `from scripts.common` → `from common`）
- 完整验真：push 后立即 `git ls-remote` 检查 HEAD/main/master/tag 对齐

### v2.1 (字幕烧入 + 视频后期工业化)
- `scripts/stage10_subtitle_burn.py`（FFmpeg drawtext 硬字幕，12.2KB / 318 行）
- 4 道守门：时长对齐 / 分辨率对齐 / 码率 ≤12M / 字幕完整
- 双产物：mp4 + srt 字幕文件 + json 质检报告
- 4 个 bug 修复（字幕越界 / 编码不兼容 / 缩放失真 / OOM）

### v3.0 (景母图 + 全链路 demo 闭环)
- 7 张母图 approved（C01 萧珩 / C02 柳如烟 / C03 沈墨寒 / S01 萧家祠堂 / P01 玉简 / P02 丹药 + 风景图），成本 ¥1.20
- 6 shot 镜头图 + 6 视频 + Stage 9/10/11/12 后期产物（master_30s.mp4 + 字幕 + 封面 + 质检报告）
- 总成本 ¥8.00，~25min
- 修复 4 个隐蔽 bug（视频门禁 / 角色名空格 / 对话检测 / 核心冲突识别）

### v3.1 (Stage 0 治本改造)
- WORKFLOW.md 重写，5 个 check 脚本工具化（退出码门禁）
- Stage 0 拆解为 7 道门禁 + 12 项预检
- `scripts/check_0_1_to_0_2.py` / `check_0_2_to_0_3.py` / `check_core_conflicts.py` / `check_stage0_readiness.py` / `check_0_5_to_1.py`
- 4 部爆款 38 集 SOP 阈值校准（视觉化密度 ≥15、爽点密度 ≥3、钩子密度 ≥7、独白分档）
- yujian_yihuafei 完整项目 49 文件进 commit fcb362a，tag v3.1.0

### v3.2 (规则集中化 + beat 标签体系)
- `scripts/stage0_rules.py`：所有阈值统一声明，5 个 check 脚本通过 import 引用
- 10 处残留硬编码全部迁移
- `scripts/beat_tags.py`：情绪节拍标签 4 组（开篇爆点 / 打脸循环 / 反转组 / 悬念钩子）
- Stage 0 门禁从数量校验重构为结构完整性校验（5 条硬门禁 + WARN 视觉可拍性 + 数量指标降参考值）
- 字数算法虚高修复 / 钩子`？`误匹配修复 / check_stage0_readiness.py 硬编码修复 / adapt_novel.py `--phase` 拆分落地
- git commit 5d176d3 + tag v3.2.2

### v4.0 (三层资产管线 + SOP 可视化)
- `scripts/novel_to_source.py`：小说 → 资产定义桥接（读前 30000 字 → LLM 提取角色/场景/道具 JSON → 写入 source/source.md + original_novel.md）
- `scripts/compile_sop_html.py`：SOP 流水线可视化 HTML 生成器（15 Stage / 43 脚本 / 25 门禁，数据 Python dict 维护）
- sop_pipeline.html：交互式流水线页面（搜索/展开/门禁标记/脚本弹窗，浏览器直接打开）
- Layer 1/2/3 三层管线总图落地（剧情线 / 资产定义线 / 生产过滤线）
- workload 文档清理 331MB（demo 项目 + 废弃脚本 + 临时文件）
- git commit 854d41b + tag v4.0.0

### v4.0.1 (小环节验证门禁铁律)
- SKILL.md 铁律：每小环节 SOP 自检 + 规则库调阅 + 交互确认三件套（粒度到 stage0.0 / stage0.1a 这种子环节）
- 交互确认必须贴文件地址（绝对路径 + 行号 + 确认问题 1-2 句）
- 生成参数记录铁律：成功生成图片/视频后必须记录参数到 `<project>/output/_generation_log.jsonl`（model + size + seed + cost + prompt 摘要）

### v4.0.2 (BailianModels 模型清单入库)
- `scripts/common.py` 加 `BailianModels` 类：28 个 image 模型 + 29 个 chat 模型集中声明
- 默认 chat 模型切到 `qwen3.5-flash`（更低成本 + 高可用）
- SKILL.md 铁律补全：成功生成记录 `model / params / cost_estimate_yuan / latency_ms`

### v4.0.3 (novel_to_source 默认模型切换)
- `novel_to_source.py` 默认模型改为 `qwen3.7-plus`（qwen3.5 系列 403 free tier 耗尽，按模型独立计算非账户级开关）
- 17 个资产定义写入 source.md（6 角色 + 6 场景 + 5 道具）
- 修复 `write_source_md` 覆盖 bug（改为按节合并）
- 学到：百炼 free tier 是单模型独立计算，403 时换不同代次模型而非怀疑账户级开关

### v4.0.4 (novel_to_source 缓存层 + 模糊匹配)
- `_assets_cache.json` 缓存层：`load_cache` / `save_cache` / `merge_assets_by_id`（基于名称模糊匹配，阈值 0.75）
- 缓存污染修复：S07 / S08 合并到 S03 / S04；P06 保留
- 资产稳定：18 资产（6 角色 + 6 场景 + 6 道具）
- 新增 `--section story` 模式（`call_llm_for_story` + story prompt）

### v4.0.5 (Stage 0 SOP 修订 + 5 文档同步)
- **Stage 0 SOP 修订要点**：
  - 0.0 预检（12 项硬门禁）→ 0.1a 全文扫描 + 0.1b 冲突爽点钩子提取 + 0.1c 小说资产提取（**三路并行**）→ 反馈门禁 → 0.2 分集规划（全集骨架，不固定集数）→ 0.3a 单集剧本 → 0.3b per-episode 资产挑选（从全集 grep）→ 0.4 视觉化检查 → 0.5 可生产性审查 → Stage 1
  - 完整 0.0→0.5 流程图见 `WORKFLOW.md` `## Stage 0 全流程图` 章节
  - 资产挑选三路并行的原因：小说负责全量定义（角色外貌/场景陈设/道具描述），剧本只输出实际使用的资产。`compile_asset_manifest` + `merge_with_existing` 保留全量定义但只生产剧本实际需要的资产
- **v4.0.6 已交付**：`scripts/gen_episode_plan.py` (12.4KB / 219 行) — Stage 0.2 全集骨架生成器（OpenAI SDK + qwen3.7-plus，4 类钩子选 1、不固定集数、镜头数/时长档/角色数/beat 标签硬门禁）
- 脚本改动：
  - `scripts/adapt_novel.py` — 长人名提取修复（伊莎贝拉夫人 6-gram 滤碎片，4-gram/5-gram 取消"后面不接 CJK"边界）
  - `scripts/check_0_1_to_0_2.py` — GBK stdout 保护
  - `scripts/check_stage0_readiness.py` — 表格行匹配 + 调性多字段 + 主技法 fallback + readiness_threshold
  - `sop_pipeline.html` — 时间戳更新
- 文档改动（v4.0.0 → v4.0.5）：
  - `README.md` — 当前版本 4.0.5；新增 v4.0.1-v4.0.5 章节
  - `AGENTS.md` — Stage 编号修复；v4.0.1-v4.0.5 章节
  - `SKILL.md` — v4.0.1-v4.0.5 章节
  - `QUICKSTART.md` — "14 Stage" → "15 Stage"；v4.0.1-v4.0.5 章节
  - `用户手册.md` — Stage 5 后的重复 Stage 0.5 章节删除（位置错误：违反 Stage 0 末尾、Stage 1 之前 拍板）；"14 Stage" → "15 Stage"；v4.0.1-v4.0.5 章节
  - `CHANGELOG.md` — v4.0.4 SOP 修订条目
  - `WORKFLOW.md` — Stage 0 全流程图 v4.0.4 修订

### v4.0.6 (Stage 0.2 全集骨架生成器)
- 新建 `scripts/gen_episode_plan.py`（12.4KB / 219 行）— Stage 0.2 全集骨架生成器
  - OpenAI SDK + qwen3.7-plus 后端
  - 4 类钩子选 1（hook_suspense / crisis / mystery / twist）
  - 不固定集数（5 集软约束，从原始 v0.1 R1 重置版）
  - 90s 标准集 / 120s 首集或付费点集
  - 镜头数 / 时长档 / 角色数 / beat 标签硬门禁
- 脚本改动：
  - `scripts/adapt_novel.py` — 长人名提取修复（伊莎贝拉夫人 6-gram 滤碎片，4-gram/5-gram 取消"后面不接 CJK"边界）
  - `scripts/check_0_1_to_0_2.py` — GBK stdout 保护
  - `scripts/check_stage0_readiness.py` — 表格行匹配 + 调性多字段 + 主技法 fallback + readiness_threshold
  - `sop_pipeline.html` — 时间戳更新
- 决策：
  - 单集时长：30s 旧规则 → 90s 标准 / 120s 首集/付费点（v4.0.6 script-format-standard.md 拍板）
  - 钩子规则：每集≥3 → 每集选 1 类（30s 容量不足以埋 3 个钩子）
  - 全集集数：80 集硬约束 → 5 集软约束（适应测试项目规模）
  - 开篇策略：首集"只埋钩子不打脸"（已写入 SYSTEM_PROMPT）

### v4.0.7 (character_profiles.md n-gram 碎片治本)
- 问题诊断：`adapt_novel.py` 的 `extract_characters()` 函数用 4-6 gram 窗口滑动，把"角色+虚词/动词片段"（如"萧珩从储物袋"）误识别为角色名
- 治本：adapt_novel.py 加白名单过滤（+91 行）：
  - `_load_character_whitelist` — 从 `project_spec.json` 加载已知角色白名单
  - `_filter_characters_by_whitelist` — 三段式过滤（n-gram 候选 → 前缀匹配还原 → 真名强制注入）
  - 6 真名全部恢复：4 个前缀匹配还原 + 2 个强制注入（玄冰宫掌门/逸轩）
- 治标：`character_profiles.md` 重建为 design 阶段产物（5 维人设标签富字段版）
- 责任划分（自渡拍板 B）：
  - `adapt_novel.py` 归素材提取（白名单过滤 + 6 真名）
  - 富化归 design 阶段（character_profiles.md 不再被脚本覆盖）
- 5 维人设标签：标志性动作 / 外貌特征 / 专属道具 / 弱点 / 金句

### v4.0.28 (beat 标签统一配置 + 4 固化脚本 --project 化 + 删旧脚本)

- **核心**：`config/beat_tags_enum.json`（独立配置）替代 beat_tags.py 内置常量，beat_tags.py 和 write_episode_from_design.py 均从该配置加载
- **4 脚本固化 + --project 参数化**（不再硬编码项目路径）：
  - `per_episode_assets.py` — Stage 0.3b per-episode 资产挑选
  - `check_0_3_to_0_4.py` — Stage 0.3→0.4 反馈门禁
  - `check_0_4_visual.py` — Stage 0.4 视觉化检查
  - `check_0_5_producibility.py` — Stage 0.5 可生产性
- **删旧脚本**：check_producibility.py / check_visual.py / 临时 _tmp_*.py 等
- **Stage 0 SOP 铁律版固化**：`references/stage0-sop.md` 重写为强制版

### v4.0.29 (ensure_project_skeleton + 去硬编码 + PowerShell 必设 + 拆分 skill)

- **`check_stage0_readiness.py` 新增 `ensure_project_skeleton()`**：新项目跑 readiness 检查时，缺失 ctl/project_spec.json 自动建 ctl/ + 写骨架 + 提示填字段；老项目不受影响
- **5 批量脚本去硬编码**：所有 `range(1, 11)` 改为 `range(1, get_episode_count(Path(PROJ)) + 1)`，common.py 新增 `get_episode_count()`（数 episode_plan.md 的 `## Episode` 标题数；fallback 10）
- **集号规范统一 NN=01-99**：SKILL.md / stage0-sop.md 全部加注释；100+ 集需扩展位宽到 3 位
- **PowerShell 必设段落（治本终端乱码）**：SKILL.md / stage0-sop.md / QUICKSTART.md / 用户手册"中文题字乱码"章节全部写入 `$OutputEncoding + [Console]::OutputEncoding + chcp 65001` 三行设置
- **拆分独立 skill novel-to-manga-studio**（派生副本，不推送，跟主项目无关）：15 脚本 + config/ + rules/ + references/ 完整就位，6 道门禁端到端验证通过

### v4.0.32 (基底注入修复 + 3 模板+4 脚本+LLM 抽维度)

- **3 模板末尾加 6 占位符**：`{style_prefix}` `{scene_supplement}` `{style_suffix}` `{global_suffix}` `{style_negative}` `{global_negative_anti_conflict}`（character_identity_sheet.md 第十阶段 / scene_key_visual.md 第九段 / prop_key_visual.md 新段）
- **3 模板修真硬编码 → 变量化**：
  - 修真题材 → `{genre}` 变量（女频现代豪门/言情不再硬约束）
  - "做序号和文字简单标注" → "仅用数字 1-6 做无文字编号"（治 qwen-image-max 中文乱码/编号跳号）
- **`scripts/compile_common.py` 新增 `load_style_baseline_kwargs()`**：从 `config/style_baselines.json` 读取 13 套基底，返回 6 个字符串
- **3 compile 脚本消费基底**：`compile_character_prompts.py` / `compile_scene_prompts.py` / `compile_prop_prompts.py` 调用 `load_style_baseline_kwargs` 并传 6 个 kwargs 给 `fill_template`
- **`compile_prop_prompts.py` 新增 `_extract_prop_dimensions_llm()`**：用 `qwen3.7-plus` 从外观抽 4 维度（材质/造型/锚点/环境），治"prop 模板简陋"根因（keyword 字典匹配失败全空）
- **P01 荷包治本成功**：精致刺绣荷包 + 朱红锦缎 + 金线刺绣 + 蝴蝶刺绣 + 盘扣 + 流苏 + 玛瑙挂坠（v4.0.32 跑图通过）
- **未解的根因（v5.0 治本）**：
  - P03 茶杯：qwen-image-plus 强叙事模型把"红花/下毒"画成"血+药丸"，需 source.md 改或换模型
  - S01 场景：qwen-image-plus 强叙事模型"丰富"全景图（加血+人物+文字），需 prompt 加 negative
- **v4 停更说明**：v4.0.32 是 v4 最后一个修复版本。后续问题迁到 v5.0 解决（v5.0 是无限画布节点编辑器，已在 v5-init 分支起步）

### v4.0.8 (Stage 0 伪需求硬约束降级 B 方案)
- **决策**：9 条规则统一一套参考值（不分档），5 档时长档位作为元信息保留（自渡拍板 B）
- **哲学**：既然规则降级为 INFO（不阻塞），30s/60s/long 集为什么需要"精细化"参考值？答案是统一一套才是顺"伪需求"哲学
- **scripts/stage0_rules.py 改动**（+987 字节）：
  - 9 条规则改 flat 单值：字≤1000 / 视≥15 / 爽≥3 / 钩≥7 / 角≤5 / 场≤3 / 台≤5 / 旁≤30%
  - 5 档时长档位加 90s/120s：STANDARD_90S=90 / OPENING_120S=120
  - get_tier() 5 档化：short_30s / medium_60s / standard_90s / opening_120s / long
  - 9 个查询函数改返回常量（duration 参数仅作兼容）
  - SOLO_RATIO_MAX 独白比例按主技法分档保留（真实逻辑不分档不可简化）
  - STAGE0_RULES_VERSION：4.0.0 → 4.0.8
- **scripts/check_0_2_to_0_3.py 改动**（+308 字节）：
  - 4 个 visual check 反逻辑修（severity 不再是 FAIL）：
    - check_design_visual_density：failed→WARN, passed→INFO
    - check_design_core_conflict：missing→WARN, present→INFO
    - check_design_hook：missing→WARN, present→INFO
    - check_design_metadata：missing→WARN, present→INFO
  - 6 个 reference check 永远 INFO + blocking False：
    - check_design_word_count / scene_count / solo_ratio / dialogue_count / shuang_density / hook_density
- **端到端验证**：写测试剧本第01集_test_v408.md（90s 集，663 字，4 场景，7 句台词，5 钩子），跑 check_0_2_to_0_3.py：Layer2 11 项全 INFO ✓，Layer3 6 项全 INFO ✓（场景/台词/钩子超参考不阻塞）

