# QUICKSTART

## PowerShell 必设（首次使用前）

PowerShell 默认 GBK 编码会导致脚本 stdout 中文乱码（落盘 JSON 正常，终端打印乱）。一次性设置：

```powershell
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
chcp 65001 | Out-Null
```

保存到 profile 永久生效：`notepad $PROFILE`，把上面三行加进去。脚本内部已设 `sys.stdout.reconfigure(encoding='utf-8')`，但 PowerShell 的 `$OutputEncoding` 是独立的，必须 shell 端设。

## 交互合约快速参考

每个 Stage 启动时，按统一的交互格式执行：

| 环节 | 你会看到什么 | 你需要做什么 |
|------|------------|------------|
| 我呈现 | 输出内容 + 相关文件 | 检查内容是否合理 |
| 你决策 | 一组选项或确认请求 | 选择 + 确认 |
| 写入 | 决策写入项目文件 | — |
| 门禁 | 决策通过后自动继续 | 卡住时决定方向 |

详情参见 WORKFLOW.md 每个 Stage 的「交互合约」表格。

## 一键跑全链 (v1.1.4+ 推荐)

如果项目已初始化且 source.md 已填好，可用 orchestrator 一条命令跑全链：

```powershell
python scripts\orchestrator.py <项目路径>
```

9 步顺序: validate → inherit → manifest → 5类prompt → gate → unlock → 生成图 → 复检 → 报告。

常用选项：
- `--only-steps 1,2,3` 只跑前 3 步
- `--start-step 4` 从第 4 步开始
- `--keep-going` 遇错继续（默认停）
- `--no-generate` 跳过 Step 7（不出图）
- `--dry-run` 只看不会改

## 跨集继承 (v1.1.4+)

从已有剧集复制参考资产创建新剧集，避免从零开始：

```powershell
python scripts\spec_generator.py --from <源项目> --slug <新项目> --inherit C01 --inherit S01
```

会复制源项目的 C01/S01 资产 + 调整 spec 字段到新项目。

## 方式一：从小说自动改编（推荐）

```powershell
# 一条命令：分析题材→匹配赛道→分集规划→首集模板→视觉化评分
python scripts\script_module.py --novel "我的小说.txt" --output my_project --episodes 80 --check
```

产出：
- `analysis_report.md` — 题材分析 + 市场潜力评分
- `character_profiles.md` — 角色提取
- `episode_plan.md` — 分集规划 + 情绪曲线
- `episodes/第01集.md` — 首集剧本模板

视觉化评分 ≥ 80 可直接投稿。

### 剧本阶段必做检查
1. 逐镜标注动作难度等级 ✅/⚠️/❌
2. 通过可生产性审查（无 ❌ 等级动作）
3. 确认台词数量和场景数量符合当前标准
4. **频段+调性已走 C 通道确认**（`genre.freq.reviewed=true` + `genre.narrative_tone.user_confirmed=true`，0.1→0.2 门禁硬要求）

## 方式二：从已有剧本开始

### 1. 新建项目

**选项 A — 从零开始**：

```powershell
python scripts\init_project.py --slug demo_ep01 --title "Demo Episode 01"
```

**选项 B — 从已有剧集复制**（v1.1.4+，推荐用于系列剧）：

```powershell
python scripts\spec_generator.py --from demo_ep01 --slug demo_ep02 --inherit C01 --inherit C02
```

项目创建在 `projects/demo_ep01/`。

### 2. 填写剧本

编辑 `projects/demo_ep01/source/source.md`，至少写入：
- 一句话故事
- 主要角色
- 主要场景
- 分镜或剧情段落
- 视觉风格要求

### 3. 填写项目规格

编辑 `projects/demo_ep01/ctl/project_spec.json`，然后验证：

```powershell
python scripts\validate_project.py projects\demo_ep01
```

### 4. 写 Prompt

参考模板：`prompts/character_identity_sheet.md`、`prompts/storyboard_6panel.md`、`prompts/video_prompt_100char.md`

编译前先检查动作等级（参见 `references/script-format-standard.md` 镜头动作难度分级）。

生成前先执行 Gate：

```powershell
python scripts\prompt_gate_check.py projects\demo_ep01
```

### 5. Provider Gate

默认不调用任何外部服务。先配置 `projects/demo_ep01/ctl/provider_gate.json`，然后验证：

```powershell
python scripts\provider_gate_check.py projects\demo_ep01
```

### 6. 资产登记

生成或导入资产后登记：

```powershell
python scripts\asset_version_register.py projects\demo_ep01 --asset-id C01 --file assets/characters/C01_identity_v001.png --type character_image --status needs_user_review
```

用户确认后再改为 `approved`。

### 7. 视频/图像生成（分阶段流程）

```powershell
# 1. 先过 Provider Gate：确认模型可用
python scripts\provider_gate_check.py projects\demo_ep01
# 2. 试生成：先出1-2镜做 review（通过项目级脚本调用模型 API）
# 3. review 通过后，分批批量生成（每批≤5镜，逐批 review）
```

### 8. 打包交付

```powershell
python scripts\package_project.py projects\demo_ep01
```

### 9. 后期剪辑（Stage 10）

包交付后进入后期阶段，包括：

1. **筛选粗剪**：按故事板顺序排列镜头，剔除瑕疵片段，保留每镜最优版
2. **精剪转场**：根据镜头衔接方式选择转场——闪黑（场景切换/情绪转折）、叠化（卡顿柔化）、硬切（连贯动作）
3. **配乐音效**：确认 BGM 方向和氛围
4. **终版导出**：9:16 竖屏/16:9 横屏，中文文字后期合成（不依赖模型生成），输出可发布格式

导出前确保 `edit_cutlist.json` 已完成，所有镜头有明确的转场方案。


## 小说→资产桥接 (v4.0+)

从小说原文自动提取角色外貌/场景陈设/道具描述，写入 source/source.md + original_novel.md：

```powershell
python scripts\novel_to_source.py --project projects\my_project --section characters
python scripts\novel_to_source.py --project projects\my_project --section scenes
python scripts\novel_to_source.py --project projects\my_project --section props
python scripts\novel_to_source.py --project projects\my_project --section all  # 全量提取
```

产出 3 条路线独立自治：Layer 1 剧情线（小说→剧本→分镜 via adapt_novel）、Layer 2 资产定义线（小说→资产定义 via novel_to_source）、Layer 3 生产过滤线（剧本→compile_asset_manifest→实际生产清单）。

## SOP 可视化 (v4.0+)

一键生成交互式 SOP 流水线 HTML：

```powershell
# 仅生成 HTML
python scripts\compile_sop_html.py

# HTTP 服务 + 浏览器打开
python scripts\compile_sop_html.py --serve

# 热重载模式（监听 WORKFLOW.md 变更，浏览器自动刷新）
python scripts\compile_sop_html.py --serve --watch
```

15 个 Stage / 43 个脚本 / 25 道门禁，支持搜索/展开/门禁标记/脚本弹窗。零额外依赖（--watch 建议 `pip install watchdog`）。

## Stage 0 情绪节拍标签 (v4.0+)

`scripts/beat_tags.py` 定义了 4 组情绪节拍标签，用于剧本中标记关键节奏点：

| 组 | 标签 | 用途 |
|----|------|------|
| 开篇爆点 | `开篇视觉奇观` `强冲突开场` | 前 5 秒必须有其一，否则 FAIL |
| 打脸循环 | `被打脸` `打脸反击` | 必须至少一次完整"被低估→证明→打脸"循环 |
| 反转组 | `反转` `身份暴露` `揭露真相` | 至少一个反转点 |
| 悬念钩子 | `悬念钩子` `结尾钩子` | 结尾必须明确钩子，否则 FAIL |

用法：`[beat:开篇视觉奇观]` 写在对应镜头或段落行。

---

## 版本

- **v4.0.32** — 基底注入修复（3 模板+4 脚本+LLM 抽维度）：3 模板末尾加 6 占位符 + 修真硬编码 → 变量化 + `load_style_baseline_kwargs()` 注入 6 kwargs + prop LLM 抽 4 维度。**v4 停更声明**：后续问题迁 v5.0
- **v4.0.29** — `check_stage0_readiness.py` 新项目自动 init 兜底（`ctl/project_spec.json` 缺失时自动建骨架+提示填字段，老项目不受影响）+ 5 批量脚本去硬编码（`range(1, 11)` → `get_episode_count()`）+ 集号规范统一 NN=01-99
- **v4.0.28** — beat 标签统一到 `config/beat_tags_enum.json` + 4 个固化脚本加 `--project` 参数 + 删旧脚本（`check_producibility.py` / `check_visual.py` 等）
- **v4.0.8** — Stage 0 伪需求硬约束降级 B 方案：9 条规则统一参考值（不分档）+ 5 档时长档位元信息；check_0_2_to_0_3.py 4 visual FAIL→WARN + 6 reference 全 INFO
- **v4.0.7** — character_profiles.md n-gram 碎片治本：adapt_novel.py 白名单过滤（+91 行）+ 6 真名恢复（4 前缀匹配 + 2 强制注入）+ 富化归 design 阶段
- **v4.0.6** — Stage 0.2 全集骨架生成器（gen_episode_plan.py 12.4KB/219 行）+ 5 决策（时长 90s/120s、钩子选 1、集数 5 软约束、首集"只埋钩子不打脸"、adapt_novel 长人名修复）
- **v4.0.5** — Stage 0 SOP 修订（adapt_novel.py 长人名提取修复 + 3 check 脚本优化）+ 5 文档同步 v4.0.0 → v4.0.5
- **v4.0.4** — novel_to_source 缓存层 + 名称模糊匹配 + story 提取模式
- **v4.0.16** — 题材自动分类器（不调 LLM 纯关键词统计）+ EP04-05 修真覆盖稳定性验证
- **v4.0.15** — 修真 FALLBACK 5→20 句 + 修真 positive 词表 237→303 词（源小说反推 66 词不含动作词）
- **v4.0.14** — 题材自适应空镜过滤治本：rules/genre_lexicon.json + scripts/genre_lexicon.py；修真正负修真场景词显式收录
- **v4.0.3** — novel_to_source 默认模型切 qwen3.7-plus；17 资产定义写入 source.md
- **v4.0.2** — BailianModels 模型清单入库 common.py；默认 qwen3.5-flash；生成参数记录铁律
- **v4.0.1** — SKILL.md 铁律：每小环节 SOP 自检 + 规则库调阅 + 交互确认（必须贴文件地址）
- **v4.0.0** — 三层资产管线（novel_to_source.py）+ SOP 可视化（compile_sop_html.py）+ Stage 0 beat 标签体系（beat_tags.py）, 5 硬门禁重构
- **v3.2.2** — 规则集中化 + beat_tags.py 初版
- **v1.1.10** — GBK 治本
- **v1.1.9** — State Machine + 命名对齐
- **v1.1.8** — 视频链路落地

完整历史见 [README.md](./README.md#版本) `## 版本` 章节。

## 参考文档

- `docs/STATE_MACHINE.md` — 工作流状态机（4 状态 + 转换规则 + 失败重试路径）
- `docs/wan26-2-7-i2v-params.md` — 视频生成参数（wan2.6/2.7 双方案 + 9 失败路径记录）
- `docs/paywall-integration.md` — 付费墙集成参考
