# 自渡动画工作室 v1.0 — 交互合约版

## 总原则

这套流程优先保证可控、可审计、可复用。

- 先故事，后资产。
- 先 Gate，后生成。
- 先单张验证，后批量。
- 先人工审批，后进入下游。
- 所有输出都要落盘、登记、可追踪。
- 图片默认强制 16:9；除非用户明确覆盖，角色设定图、场景图、故事板、首帧和交付图片都不得使用 1:1。

---

## 交互合约模板（每个 Stage 统一格式）

```
### 交互合约

| 环节 | 说明 |
|------|------|
| 我呈现 | 我展示什么、以什么格式展示 |
| 你决策 | 你需要做什么选择、选什么 |
| 写入 | 决策结果写入哪个文件、哪些字段 |
| 门禁 | 什么条件才算通过、才能进入下一阶段 |
```

以下每个 Stage 都按此格式定义。

---
## 三层管线总图：小说 → 资产 → 生产

整个流水线从小说到漫剧最终成片，资产走三条路线：

```
                    ┌─────────────────────────────────────┐
                    │              [小说原文]               │
                    └──────────┬──────────┬────────────────┘
                               │          │
              ┌────────────────┘          └──────────────┐
              ▼                                            ▼
   ┌─────────────────────┐                  ┌──────────────────────────┐
   │  Layer 1: 剧情线     │                  │  Layer 2: 资产定义线      │
   │  adapt_novel.py       │                  │  novel_to_source.py       │
   │  提取冲突/爽点/钩子    │                  │  提取角色外貌/场景陈设/    │
   │  输出分析报告         │                  │  道具描述                 │
   └─────────┬───────────┘                  │  输出 source.md           │
             │                              └────────────┬─────────────┘
             ▼                                           ▼
   ┌─────────────────────┐                  ┌──────────────────────────┐
   │  剧本写作 (Stage 0)  │                  │  compile_asset_manifest   │
   │  输出 episode_plan   │                  │  输出 asset_manifest.json  │
   │  + 单集剧本           │                  │  (全量资产词典)            │
   └─────────┬───────────┘                  └────────────┬─────────────┘
             │                                           │
             └──────────────┬─────────────────────────────┘
                            ▼
              ┌──────────────────────────────┐
              │  Layer 3: 生产过滤线           │
              │  剧本指定本集用什么资产 →        │
              │  inherit_assets + merge_existing│
              │  → 只生产本集实际出现的角色/场景/ │
              │  道具（演员妆造完但不上场的角色   │
              │  不生成）                      │
              └──────────────┬───────────────┘
                             ▼
              ┌──────────────────────────────┐
              │  生成执行 (Stage 3-8)          │
              │  角色母图 → 场景图 → 道具图 →   │
              │  故事板 → 镜头图 → 视频         │
              └──────────────────────────────┘
```

### 三条线的分工原则

**Layer 1（剧情线）**：从小说里提取故事核心——谁跟谁冲突、爽点在哪、钩子怎么埋。输出是素材提取报告（analysis_report.md），给写剧本的人用。剧本写出来的是「这集讲什么」，不是「角色长什么样」。

**Layer 2（资产定义线）**：从小说里提取角色外貌、场景陈设、道具描述——小说里写了那个角色穿什么颜色的衣服、脸上有什么特征、场景里摆了什么东西，这些信息在剧本里会被砍掉，但作画需要。输出是 source.md（资产词典），给 compile_asset_manifest 用。

**Layer 3（生产过滤线）**：剧本写好后，compile_asset_manifest 只生成剧本实际用到的人物和场景的资产清单。小说里有二十个角色，但这一集只有三个上场——那就只生成这三个的资产。这是 merge_with_existing 和 inherit_assets 在做的事。

### 为什么这样分

小说是唯一有完整描述的地方。剧本把 30 万字压缩到 30 秒，角色外貌、场景陈设、道具细节这些信息第一个被砍。如果资产定义也从剧本走，就会丢失大量关键信息——「沈墨寒穿玄色长袍、腰间佩玉、手上火纹」在剧本里只会写成「沈墨寒冷笑」。

但如果资产直接从小说全部生成，又会浪费——小说里角色去了二十个场景，但这集只用一个祠堂。所以 Layer 3 的过滤是必需的最后一道闸。

### 工具和命令

```
# Layer 2: 小说 → 资产定义（第一次创建项目时跑一次）
python scripts/novel_to_source.py <小说文件> --project <项目目录>
  → 输出 source/source.md（结构化角色/场景/道具定义）

# Layer 3: 剧本 → 生产过滤（每集跑一次）
python scripts/compile_asset_manifest.py <项目目录>
  → 输出 ctl/asset_manifest.json（仅本集需要的资产）
```

---


## Stage -1：立项评估

目标：判断项目是否值得做，以及用什么方式做。

输入：题材、平台、目标受众、集数和时长、预算、风格方向、候选模型
输出：`ctl/project_spec.json`、风险清单、推荐路线、模型 benchmark 报告

### ① 成本估算

| 环节 | 说明 |
|------|------|
| 我呈现 | 按总镜头数和单次生成成本（约2-3元/视频，0.1-0.3元/图）算出总预算范围，加上预估重出率，给出预算红线和推荐预留 |
| 你决策 | 确认预算上限 X 元，或提出调整要求 |
| 写入 | 确认结果写入 project_spec.budget（total_budget_yuan, user_approved） |
| 门禁 | budget.user_approved == true |

### ② 模型能力审计

| 环节 | 说明 |
|------|------|
| 我呈现 | 列出候选图像模型和视频模型。用同一 prompt 出 3-5 张 test shot，对比每模型的风格吻合度、角色一致性、动作可实现性、单张成本。展示对比表格 |
| 你决策 | 选择 1 个图像主力模型和 1 个视频主力模型 |
| 写入 | 选择结果写入 project_spec.model_selection（image_model, video_model, benchmark_notes） |
| 门禁 | model_selection 两个主力模型均已选定 |

### ③ 角色一致性路线选择

**两条路线，项目启动时必选其一：**

| 路线 | 状态 | 用在哪 | 特点 |
|------|------|--------|------|
| i2i（图生图） | 主力 | 精品管线、角色一致性要求高的项目 | 用已 approved 角色图/场景图作为参考图再生成。非 pro 模型（如 wan2.7-image）质量稳定，但依赖固定底图。每角色需备3张以上参考图（正/侧/3/4角） |
| prompt_based（纯文生图） | 备用/快速管线 | 素材不足或周期短的项目 | 靠定妆三件套（Headshot/Costume/Accessory）的精确关键词驱动。角色一致性波动风险高，需人工审查崩脸/性转 |

选择结果写入 project_spec.character_consistency_path（i2i / prompt_based）。

### ④ 风格锚点定义与锁定

| 环节 | 说明 |
|------|------|
| 我呈现 | 用已选模型出 2-3 张风格 test shot（至少覆盖 1 角色 + 1 场景），展示效果图 |
| 你决策 | 从 test shot 中选择并锁定风格；或要求调整方向后重出；锁定后不可单独变更，变更则退回产线重出所有资产 |
| 写入 | 锁定结果写入 project_spec.style_anchor（description, keywords, test_shot_files, user_approved, locked=true, lock_date=now） |
| 门禁 | style_anchor.locked == true && style_anchor.user_approved == true |

### ⑤ 市场竞争力评估

目标：判断这个题材有没有爆款潜力，避免在饱和赛道白费力气。

| 环节 | 说明 |
|------|------|
| 我呈现 | 展示赛道竞争热度分析、人群匹配度、差异化空间、爆款潜力预估 |
| 你决策 | 确认题材有竞争力，或提出方向调整 |
| 写入 | 评估结果写入 project_spec.market_position（niche, differentiation, hot_ranking, user_approved） |
| 门禁 | market_position.user_approved == true |

### ⑥ 原有评估

| 环节 | 说明 |
|------|------|
| 我呈现 | 展示题材合规结论、平台适配分析、目标受众画像、风险清单 |
| 你决策 | 确认项目可行或提出顾虑 |
| 写入 | 评估结果写入 project_spec.status（draft / approved）, risks 字段 |
| 门禁 | project_spec.status == "approved" |

**总门禁**：①②③④⑤⑥六项全部通过，即 project_spec.status=="approved"、budget.user_approved==true、character_consistency_path已选、style_anchor.locked==true、market_position.user_approved==true → 进入 Stage 0。

---

## Stage 0：故事与剧本整理

目标：把故事（或小说原文）变成可生产输入 `source/source.md`。

### Stage 0 全流程图（v4.0.4 修订）

```
0.0 预检（12项硬门禁）
  ↓ 通过
0.1a 全文扫描 ──┐  ←adapt_novel.py --phase full-scan
                ├── 并行：0.1b 素材提取 + novel_to_source.py 全量资产
0.1b 素材分析 ──┘  ←adapt_novel.py --phase extract
  ↓ 0.1→0.2 反馈门禁（素材充分性）
0.2 分集规划（episode_plan.md）
  ↓ 0.2→0.3 三层校验（结构 / 视觉可拍性 / 节奏密度参考）
0.3a 单集剧本（per-episode）
  ↓
0.3b per-episode 资产挑选（从 source.md 全集 grep 该集用到的 asset_id，写入该集 manifest）
  ↓
0.4 视觉化检查（13维）
  ↓
0.5 可生产性审查
  ↓
Stage 1 项目初始化
```

**关键设计**：
- 0.1a/0.1b 和 novel_to_source.py **并行**：前者出剧情分析，后者出全量资产定义（角色/场景/道具），两者都用同一本小说做输入
- novel_to_source.py 提取的资产必须是**全量**（不判断是否主线，小说里出现过的都收），保证 0.3b 不会漏
- 0.3b 是极轻操作：从 source.md 全集 grep 该集出场的 asset_id，**不是新生成资产**，是挑选

### Stage 0.0 预检（启动 Stage 0 必跑）

**目标**：检查小说素材就绪度，阻塞不通过则不进入 0.1。

**工具**：`scripts/check_stage0_readiness.py`

```powershell
python scripts\check_stage0_readiness.py <小说文件>
```

**检查项**（**v3.2 升级：5 项 → 12 项**）：
| # | 项 | 标准 | 阻塞 |
|---|---|---|---|
| 1 | 小说字数 | ≥1万字（够拍 ≥3 集） | ✗ 阻塞 |
| 2 | 章节数 | ≥3 章 | ✗ 阻塞 |
| 3 | 文本编码 | UTF-8 干净 | ✗ 阻塞 |
| 4 | 频段确认 | `genre.freq` 已填且 `freq_reviewed==true` | ✗ 阻塞 |
| 5 | 调性确认 | `genre.narrative_tone.user_confirmed==true` | ✗ 阻塞 |
| 6 | 主要角色 | `character_profiles.md` 有 ≥3 主要角色 | ✗ 阻塞 |
| 7 | 核心冲突 | `analysis_report.md` 含核心冲突 | ✗ 阻塞 |
| 8 | 爽点清单 | `analysis_report.md` 有 ≥3 个爽点 | ✗ 阻塞 |
| 9 | 钩子密度 | `analysis_report.md` 有 ≥2 个钩子 | ✗ 阻塞 |
| 10 | 视觉化密度 | 素材报告含视觉化场景描述 | ⚠ 警告 |
| 11 | 高张力场景 | 报告含 ≥3 处可视觉化场景 | ⚠ 警告 |
| 12 | 主技法 | `narrative.technique` 已指定 | ⚠ 警告 |

**门禁**：跑出 `source/_check_0_0.json` 且阻塞项全 ✓ → 解锁 0.1。警告项不阻塞但需用户拍板。

**v3.2 集中规则**：所有阈值（字数阈值、视觉化密度、爽点密度、钩子密度、独白上限、旁白上限、角色上限、场景上限、Stage 0 12 项硬门禁）统一从 `scripts/stage0_rules.py` 读取，4 部爆款实战校准。

### 0.1 小说素材提取（v3.1 拆 0.1a + 0.1b）

**v3.1 重大改造**：0.1 拆分为 0.1a（全文扫描）+ 0.1b（素材提取）。**0.1a 不通过禁止进 0.1b**——手里没"全文地图"就开写等于盲人摸象（v3.0 R2 错位根因）。

**改版前（v3.0）**：直接调 adapt_novel.py 一次，写 analysis_report.md → **R2 错位根因**（只用第 1 章印象）

**改版后（v3.1）**：先扫全文章节结构 + 定位高潮段，再选点 → **手里有地图不迷路**

#### 0.1a 全文扫描（**强制**）

**目标**：扫完整小说，定位高潮段、冲突主线、节奏落点。

**输入**：完整小说
**输出**：
- `source/_full_scan.md`（全文章节结构 + 3-5 个高潮段定位）
- `source/_conflict_map.md`（核心冲突 1-2 个 + 副线 1-2 个）
- `source/_pacing_plan.md`（每集要落在哪个高潮段）

**工具**：
```powershell
python scripts\adapt_novel.py <小说文件> --phase full-scan
  → 扫全文，输出 _full_scan.md / _conflict_map.md / _pacing_plan.md
```

**门禁**：必须列出 ≥3 个高潮段 + ≥2 个冲突 + 每集在 pacing_plan 中有对应高潮段 → 跑出 `source/_check_0_1a.json`

#### 0.1b 素材提取（在 0.1a 基础上）

**目标**：从 0.1a 定位的高潮段中**选点**——爽点、钩子、高张力片段。

**输入**：0.1a 产出的 _full_scan.md / _conflict_map.md / _pacing_plan.md
**输出**：
- `source/analysis_report.md`（核心冲突/爽点/钩子/高张力 + 删除建议 + 素材价值判断）
- `source/character_profiles.md`（角色设定）
- `source/scene_tension_map`（高张力场景分布图）

**工具**：
```powershell
python scripts\adapt_novel.py <小说文件> --phase extract
  → 读 0.1a 产出，输出 analysis_report.md
  → --validate-pacing 检查：爽点/钩子必须来自 0.1a 定位的高潮段
```

**门禁**：跑出 `source/_check_0_1b.json`（PASS/FAIL）

#### 0.1c 全量资产提取（与 0.1a/0.1b 并行）

**目标**：从小说中提取**全量**角色/场景/道具的视觉定义，写入 `source/source.md` 的资产节。这一步是 0.3b 的**前置准备**——0.3b 单集剧本写完后，直接从 source.md 全集里 grep 该集用到的 asset_id，不需要回头再跑一次 LLM。

**为什么是并行而不是 0.3b 之前再跑**：资产定义的全集版本与剧情分析是**不同维度**——一个是"这本小说里有什么样的演员/场景/道具"，一个是"这本小说里讲什么故事"。两者用同一本小说做输入但概念上独立，强行排序会浪费一次 LLM 调用。

**工具**：`scripts/novel_to_source.py`

```powershell
python scripts\novel_to_source.py <小说文件>
  → 读小说前 30000 字
  → LLM 提取角色 / 场景 / 道具 三个 section 的 JSON 定义
  → 写入 source/source.md（含三类资产的可读 Markdown 块）
  → source/_assets_cache.json 缓存增量（重跑不丢 review 过的人工修订）
```

**关键约束**：
- 提取必须是**全量**：不判断"是否主线"或"是否高频出现"，小说里出现过的角色/场景/道具都收
- 重跑逻辑：基于 `source/_assets_cache.json` 缓存做模糊匹配去重（jaccard 阈值 0.75），asset_id 分配后不漂移
- 跟 0.1b 关系：两者并行跑、不互相依赖。0.1b 出 analysis_report.md，0.1c 出 source.md 的资产节

**门禁**：source.md 资产节内容已 review，0.1→0.2 反馈门禁检查 source.md 存在 + 资产数 ≥ 3 角色 + ≥ 3 场景 + ≥ 3 道具

#### 原"不是分析，是采素材"原则

改编小说的第一步不是「打开第一章一句句翻译成剧本」，而是把整本小说当素材库来扫描——提取核心情节点、核心冲突、核心爽点、核心钩子。然后拿着这几个「点」，重新拼一个适合当前平台、当前时长的故事。

#### 实战技巧：先拆高潮戏，后拆日常戏

新手拆小说最容易犯的错误：从第一章按顺序逐句拆到最后一章，拆到第5章就崩了。正确的顺序是反过来：

1. **先扫全书，定位冲突最激烈的3-5个段落**——吵架、动作戏、反转、对峙、身份揭穿。不看日常，只看高潮
2. **先拆这些高潮段落**——找到了一集的情绪爆点，就知道每集应该落在哪里
3. **找到感觉了再回头拆日常戏**——有了高潮戏的标杆，日常戏就知道往哪个方向写了

这条经验来自实战：同一本小说，先拆高潮再拆日常的人，3天内能完成10集；从第一章开始拆的人，3天拆了5集还崩了两集。顺序决定了效率。

### 前置：风格预判（频段 + 叙事调性）

#### 频段判断

提取之前先用 `analyze_genre()` 判断频段。频段只影响中段技法的默认倾向，不决定结构——女频剧也是三幕式结构，男频剧也允许情绪段落化。**频段不是结构选择器**，具体见 `references/frequency-adaptation-guide.md` §3。

判定结果写入 `project_spec.json` 的 `genre.freq` 字段，用户确认后 `freq_reviewed` 置 true。

#### 叙事调性判断

LLM 根据小说内容和用户设定的 `style_anchor`，产出叙事调性标签（如"冷调重生都市复仇"、"暖色调甜宠日常"、"暗色系悬疑推理"等）。这决定了空镜描写、台词密度、情绪节奏的方向——冷调复仇的空镜用冷灰蓝绿，甜宠的空镜用暖光柔和。

判定结果写入 `project_spec.json` 的 `genre.narrative_tone` 字段，用户确认后 `user_confirmed` 置 true。

#### 重要认知

**三幕式是骨架，技法是肉，频段是口味偏好。** 骨架固定（三幕式所有剧本通用），肉按剧情需要切（5 种中段技法任选），口味偏好作参考但不锁定。情绪段落化不是女频专属，能力展示不是男频专属——技法按场景类型和剧情推动力选，不按频段锁死。混频小说按主技法判定结果策略，详见 `frequency-adaptation-guide.md` §2.5。

**提取什么**：
| 素材类型 | 说明 |
|----------|------|
| 核心冲突 | 撑起全剧的主要矛盾（1-2个，超过3个说明主线不清晰） |
| 核心爽点 | 观众看完会记住的画面（打脸爽/身份爽/甜宠爽/碾压爽/复仇爽）——找5-10个足够拍80集 |
| 核心钩子 | 让人想看下一集的那个「？」——每章结尾找 |
| 高张力片段 | 「有动作+有情绪」的可拍素材——只捡这类 |
| 删除建议 | 大段心理描写、无关背景解释、无冲突独角戏——标记为要删 |

**不做什么**：不按小说段落顺序转换、不保留没有视觉冲突的剧情、不写独角戏镜头。

**实操流程**：扫读 → 打点提取（冲突/爽点/钩子/高张力片段）→ 排除要删内容 → 用提取的点重新排情绪曲线。

**参考**：`references/novel-adaptation-rules.md`

| 环节 | 说明 |
|------|------|
| 我呈现 | 输出 source/analysis_report.md（提取的核心冲突/爽点/钩子/高张力片段 + 删除建议 + 素材价值判断） |
| 你决策 | 确认提取的素材方向正确；指出遗漏的爽点或不该删的内容 |
| 写入 | 分析报告 + source/character_profiles.md + scene_tension_map（高张力场景分布图） |
| 门禁 | 提取结论已确认（PASS/FAIL 判定） |

#### ⚡ 0.1→0.2 反馈门禁（素材充分性闭环）

素材提取完成后、进入分集规划前，检查素材是否足够撑起全剧：

| 检查项 | 最低标准 | 结果 |
|--------|----------|------|
| 核心冲突 | ≥2个明确冲突（主线+副线） | ✓/✗ |
| 爽点密度 | 爽点数 ≥ 总集数×0.3（每3集至少1个） | ✓/✗ |
| 钩子数量 | 钩子数 ≥ 总集数×0.5（每2集至少1个） | ✓/✗ |
| 高张力片段 | ≥3处可视觉化的高潮场景 | ✓/✗ |
| 角色阵容 | 主角+对手+配角 ≥3人，且关系明确 | ✓/✗ |
| 频段已确认 | `genre.freq` 字段已填且 `freq_reviewed == true` | ✓/✗ |
| 调性已确认 | `genre.narrative_tone` 已填且 `user_confirmed == true` | ✓/✗ |

**门禁**：核心冲突、角色阵容、频段、调性任一未通过的，退回 0.1 补充提取（调整关键词/扩大提取范围/人工标注）。爽点/钩子密度不足的给出建议：合并集数或人工补充素材点。频段/调性未确认的，需用户走 C 通道确认后重新跑 `adapt_novel.py` 写回。

### 0.2 分集规划（基于提取的素材重构故事线）

不是按小说章节分集。使用 0.1 提取的冲突/爽点/钩子/高张力片段，重新编排故事曲线。

| 环节 | 说明 |
|------|------|
| 我呈现 | 输出 source/episode_plan.md（分集目录，含标题/使用的核心冲突与爽点/钩子/付费卡点/情绪曲线分配） |
| 你决策 | 确认分集结构和情绪曲线；调整节奏或关键节点。特别注意：有没有哪集用了提取清单外的注水内容？ |
| 写入 | episode_plan.md + source/project_schedule.md |
| 门禁 | 分集结构已确认，情绪曲线无违反规则（连续3集强度<5等），每集都基于提取的素材而非小说原文段落 |

#### ⚡ 0.2→0.3 反馈门禁（v4.0 三层校验体系）

**v4.0 重大重构**：从「数量阈值拦截」改为「结构完整性校验」。基于四部爆款剧本分析：情绪节奏结构完整性 > 数量阈值。

**三层校验**：
- **第一层 结构骨架校验**（FAIL 阻塞）：5 条硬门禁，beat 标签校验
- **第二层 视觉可拍性校验**（WARN 不阻塞）：视觉化密度/动作等级/同镜角色/运镜/物理交互/空镜率
- **第三层 节奏密度参考**（INFO 不拦截）：字数/场景/台词/独白/旁白/爽点/钩子密度

**beat 标签体系**：在镜头标题后加 `[beat:标签名]`，四组标签覆盖开篇/打脸循环/反转/钩子。详见 `references/script-format-standard.md` § 10.5。

**工具**：`scripts/check_0_2_to_0_3.py` + `scripts/beat_tags.py`

```powershell
python scripts\check_0_2_to_0_3.py --project <项目> --episode 01
  → 输出 source/_check_0_2_to_0_3_ep01.json
  → 第一层 ✗ → 退回 0.2 补 beat 标签
  → 第二层 ✗ → 标记但不阻塞
  → 第三层 ✗ → 纯参考不拦截
```

#### 设计规则（阻塞 0.2→0.3 门禁）

| 检查项 | 30s 集阈值 | 60s 集阈值 | 长集阈值（≥3min） | 服务于 |
|--------|-----------|-----------|-------------------|--------|
| 场景数 | ≤3 场景/集 | ≤6 场景/集 | ≤6 场景/集 | 制作成本 |
| 独角戏占比 | 按主技法分档 | 按主技法分档 | 按主技法分档 | 故事节奏 |
| 台词数 | ≤50 句/集 | ≤30 句/集 | ≤30 句/集 | 节奏控制 |
| 核心冲突 | 每集 1 个 | 每集 1 个 | 每集 1-2 个 | 故事聚焦 |
| 钩子 | 每集末尾 | 每集末尾 | 每集末尾 | 留存 |
| design.json 完整 | act/has_paywall/title/core_conflict/logline 齐全 | 同左 | 同左 | 调度可追踪 |
| 付费集判定 | has_paywall 显式标记 | 同左 | 同左 | 商业化清晰 |
| 字数 | ≤700 字 | ≤1500 字 | ≤1500 字 | 信息密度 |
| 视觉化密度 | ≥15 关键词 | ≥15 关键词 | ≥15 关键词 | 可拍性 |
| 爽点密度 | ≥3 关键词 | ≥3 关键词 | ≥3 关键词 | 爆款潜力 |
| 钩子密度 | ≥7 关键词 | ≥7 关键词 | ≥7 关键词 | 留存力 |

**门禁**：设计规则任一 ✗ → 退回 0.2 修改分集规划。

#### 生产规则（不阻塞，标记至 0.5 审查）

| 检查项 | 标准 | 服务于 |
|--------|------|--------|
| 同镜角色数 | ≤2 | 角色一致性 |
| ❌ 等级动作 | 必改写 | AI 物理限制 |
| ⚠️ 等级动作 | 必拆解 | 减少废片 |
| 运镜复杂度 | 中等 | 控制变量 |
| 关键物理交互 | 必规避 | 流体/多人同步 |
| 空镜率 | 按主技法阈值 | 节奏调节 |

**门禁**：生产规则 ✗ 不阻塞进 0.3，但**写 `source/_production_risks.json` 记录**，Stage 0.5 可生产性审查时**逐项复查**。

---

### 0.3 单集剧本写作（不是填空，是重构）

不要打开小说一句句翻译。手上只有 0.1 提取的素材清单，用这些点重构剧情。

**写作前先确认**：
- 这集在推进哪个核心冲突？
- 用了提取的哪个爽点/哪个钩子？
- 删干净了没有——没有心理独白、没有背景解释、没有独角戏？

| 环节 | 说明 |
|------|------|
| 我呈现 | 输出单集剧本（source/episodes/第0N集_标题.md），含镜头/动作/台词，逐镜标注动作难度等级（✅/⚠️/❌） |
| 你决策 | 逐集确认，指出需要修改的镜头、台词或节奏问题。**重点检查**：是否有多余独角戏？是否塞了原文里不该保留的内容？ |
| 写入 | 剧本文件，格式标记使用创作期 `※` 系统 |
| 门禁 | 没有从原文照搬的段落、独角戏≤总镜头20%、所有❌等级动作已退回改写、⚠️等级动作有拆解方案；台词数量按场景类型控制在合理范围 |

### 0.3b per-episode 资产挑选（从全集 grep）

**目标**：单集剧本写完后，从 0.1c 产出的 `source/source.md` 全量资产里挑选该集**实际出场**的角色/场景/道具，写入该集独立的 `episodes/epNN/assets.md`。这一阶段不产生新资产，只做挑选。

**为什么是轻操作**：剧本已经决定了这一集演什么。在 source.md 全集里 grep 出场的 asset_id，本质是字符串匹配 + 手工校对，不调 LLM。

**输入**：
- `source/source.md`（0.1c 产出的全集资产定义）
- `source/episodes/epNN/script.md`（0.3a 写完的单集剧本）

**输出**：
- `source/episodes/epNN/assets.md`（该集用到的 asset_id 列表 + 简短描述 + source.md 全文引用）

**工具**：
```powershell
python scripts\compile_asset_manifest.py <项目目录> --episode 01
  → 读 source.md 全集 + ep01/script.md
  → grep 出场 asset_id
  → 合并已有 approved 资产（如有）
  → 输出 ctl/asset_manifest.json（ep01 子集）
```

**门禁**：ep01/assets.md 至少含 1 个 character + 1 个 scene（独角戏集至少 1 个 character + 1 个 scene），否则阻塞进 Stage 1。

#### ⚡ 0.3→0.4 反馈门禁（剧本质量闭环）

每集写完先做快速自检，通过后再进入正式校验：

| 检查项 | 标准 | 结果 |
|--------|------|------|
| 无原文照搬 | 镜头/动作/台词是重构的，不是从小说原文段落抄的 | ✓/✗ |
| 独角戏比例 | ≤20%（女主角独白/动作描写占比） | ✓/✗ |
| ❌等级动作 | 已全部改写（无流体/物理/多人同步操作） | ✓/✗ |
| ⚠️等级动作 | 有拆解方案或已降低难度 | ✓/✗ |
| 台词压缩 | ≤5句（悬疑/探案放宽至≤8句），总字数≤700字 | ✓/✗ |
| 时间线自洽 | 道具/物品符合角色在当前时间点拥有的范围 | ✓/✗ |
| 场景数 | 本集 ≤3 个场景，与 design.json 一致 | ✓/✗ |
| 源素材铁律 | 核心剧情来自源小说，无新增角色/事件/冲突/伏笔 | ✓/✗ |
| 空镜率 | 按主技法阈值达标（情绪段落化≥20%/能力展示≥15%/反转堆叠≥30%） | ✓/✗ |

**门禁**：出现 ❌ 等级动作的剧本退回 0.3 改写。其余检查项出现 ≥3 个 ✗ 退回 0.3 修改。连续 2 次修改不通过则暂停，人工介入。

---

### 0.4 视觉化检查（Show Don't Tell）

| 环节 | 说明 |
|---|---|
| 我呈现 | 运行 `scripts/check_visual.py`，输出 13 维校验结果（代词/场景/钩子/结构/付费集/logline/调性/空镜率/段密度/道具文字/场景简化/AI可行性/非视觉内容），逐项通过/不通过 |
| 你决策 | 确认是否接受评分结果；<60分退回大改，60-79分小改后重检，≥80分通过 |
| 写入 | 评分结果记入 `source/_visual_check_epNN.json` |
| 门禁 | 评分 ≥80 或用户明确豁免 |

**工具**：
```powershell
python scripts\check_visual.py --episode 01
  → 输出 source/_visual_check_ep01.json
  → 评分 <80 → 阻塞进 Stage 1
```

### 0.5 可生产性审查

**v3.1 重大改造**：把 0.2 标记的生产规则风险**逐镜审查**——这里卡的是**生产可行性**（不是设计可行性）。

| 环节 | 说明 |
|---|---|
| 我呈现 | 运行 `scripts/check_producibility.py`，输出逐镜 PASS/FAIL（角色≤2/无❌/⚠️有拆解/物理规避/商业价值保留） |
| 你决策 | 逐镜确认；被卡住的项决定是否改剧本 |
| 写入 | `source/_producibility_epNN.json`（PASS/FAIL/逐项） |
| 门禁 | 全部 PASS → 进故事板阶段；FAIL → 退回 0.3 改写 |

**工具**：
```powershell
python scripts\check_producibility.py --episode 01
  → 输出 source/_producibility_ep01.json
  → 任一 FAIL → 阻塞进 Stage 4
```

### 0.6 最终输出

整合为 `source/source.md`，包含角色列表、场景列表、道具列表、情绪曲线、分镜候选。

**规则**：角色、场景、道具必须来自剧本或用户明确补充。不添加剧本没有的东西。

---

## Stage 1：项目初始化

目标：建立标准目录、状态文件和 Gate 文件。

| 环节 | 说明 |
|------|------|
| 我呈现 | 运行 init_project.py，展示创建的项目骨架和文件清单 |
| 你决策 | 确认项目名称和目录位置 |
| 写入 | source/source.md + ctl/project_spec.json + ctl/pipeline_state.json + ctl/provider_gate.json + 目录结构 |
| 门禁 | 文件结构创建成功，validate_project.py 通过 |

---

## Stage 2：资产清单

目标：把故事需求整理成资产需求。

资产类型：character / scene / prop / storyboard / image / video / prompt

| 环节 | 说明 |
|------|------|
| 我呈现 | 从剧本提取角色、场景、道具列表，展示资产需求清单 |
| 你决策 | 确认需求；补充遗漏或标记不需要的资产 |
| 写入 | ctl/asset_manifest.json |
| 门禁 | 资产清单确认后才能在后续阶段生成资产 |

---

## Stage 3：角色母图 / 身份板 Gate

目标：建立角色一致性资产，16:9，含多视角、多姿势、表情研究。

### 核心操作：多模型版本抽卡固定角色

同一 prompt 在不同模型版本下出图效果差异很大。固定角色脸型的实操方法是「多版本抽卡」：

1. 先用主力模型出 1 版，看脸型是否符合预期
2. 如不一致，切换模型版本（如 4.5→4.1→3.1）用同一 prompt 反复出图
3. 选出脸型最一致、最接近你想象的那个版本
4. 锁定该版本后，出全身立绘 + 多角度三视图
5. 武器、服饰细节全部修到位，确保后续所有镜头以同一张参考图锚定

> 抽到的「最像」版不一定是画质最好的版——选脸型一致性优先，画质可以在后续精细化。

| 环节 | 说明 |
|------|------|
| 我呈现 | 逐个角色出母图（身份板），展示到 assets/characters/，标记为 needs_user_review。如首版脸型不一致，允许多模型版本抽卡 |
| 你决策 | 逐张确认 approved / rejected / 需要修改。如多版抽卡，选择最一致版 |
| 写入 | asset version 记录，状态变更，selected_model_version 字段 |
| 门禁 | 所有角色至少有 1 个 approved 版本才进入故事板。approved 角色资产才能作为参考图进入后续生成 |

---

## Stage 3.5：场景母图 / 关键视觉 Gate

目标：建立可复用的场景空间基准，16:9，含近中远景空间层。

| 环节 | 说明 |
|------|------|
| 我呈现 | 逐个场景出母图，展示到 assets/scenes/，标记为 needs_user_review |
| 你决策 | 逐张确认 approved / rejected / 需要修改 |
| 写入 | asset version 记录，状态变更 |
| 门禁 | 每个场景至少有 1 个 approved 母图才能作为参考图进入故事板绑定表 |

---

## Stage 4：故事板 Gate

目标：把剧情转为镜头计划板，逐格绑定参考资产。

| 环节 | 说明 |
|------|------|
| 我呈现 | 输出故事板（assets/storyboard/），每格含镜号/时长/景别/运镜/角色动作/场景/光色/情绪/音频。展示资产绑定表，逐格关联 approved 角色/场景/道具资产 |
| 你决策 | 确认故事板逻辑、节奏、资产绑定正确性 |
| 写入 | 故事板文件，asset version 记录。reference_images_used==true 且 review 通过后标记为 ref_bound_storyboard |
| 门禁 | 只有 ref_bound_storyboard 能进入首帧/视频阶段 |

---

## Stage 5：Prompt 编译

目标：把项目约束、剧本、资产、故事板编译成可生成 prompt。

### 视频 Prompt 新增要求：景别字段

每个视频 prompt 必须显式标注景别（远景 / 全景 / 中景 / 近景 / 特写）。景别在剪辑阶段直接决定镜头衔接方式，必须在本阶段确定，不留给后期猜测。

标准格式（更新版）：
```text
{景别} / {角色}在{场景}{动作}，镜头{运镜}，情绪{情绪}，光线{光线}，保持参考图一致，16:9，漫剧质感。
```

| 环节 | 说明 |
|------|------|
| 我呈现 | 输出 prompts/formal_prompts/*.md（图像prompt）和 prompts/video_prompts/*.md（视频prompt）。视频prompt默认≤100字，每镜标景别字段 |
| 你决策 | 确认 prompt 内容，关注动作难度等级是否匹配 ✅/⚠️/❌，景别是否合理 |
| 写入 | prompt 文件 |
| 门禁 | 运行 prompt_gate_check.py 通过 + 动作难度等级复查通过 + 每镜景别字段完整 |

---

## Stage 6：Provider Gate

目标：确认外部生成通道是否可用。

| 环节 | 说明 |
|------|------|
| 我呈现 | 展示 provider_gate.json 当前状态，运行 provider smoke test |
| 你决策 | 确认并批准使用外部服务（production_allowed + approved_by_user） |
| 写入 | provider_gate.json |
| 门禁 | production_allowed == true && approved_by_user == true && 至少一个 provider 状态为 smoke_test_passed |

---

## Stage 7：图像 / 视频生成

目标：执行已审批的生成任务，分阶段确保质量。

### 生成策略：区分镜头类型

不是所有镜头都用同一种生成方式。根据镜头类型选择策略：

**① 环绕/特写镜头（仅需首帧）**

如镜头围绕主体缓慢环绕、或面部特写，给 AI 一张首帧参考图即可。AI 能从首帧精准还原环绕轨迹，展示服饰细节、纹理、配饰。不需要尾帧。

> 示例：少女在苗寨中缓慢转圈展示银饰——只需一张站立位首帧，prompt 写「镜头环绕主体缓慢旋转，全方位展示服饰细节」。

**② 场景切换镜头（必须首帧+尾帧）**

涉及场景切换、人物位置变化、色调/光照变化的镜头，必须同时给首帧和尾帧。缺尾帧约束时，AI 会自由发挥：人物服饰突变、场景元素混乱、色调漂移。

> 尾帧的核心作用是控场——告诉 AI 这个镜头结束时必须长什么样。精准控制力只靠 prompt 给不了，必须首帧+尾帧双重约束。

**③ 两图拼接（角色出场/神兽飞来）**

做人物出场、神兽飞出等动态画面时，将一张图拆为两张：第一张只有空场景，第二张在场景中加入人物。分两次生成：
1. 空场景图 → 生成缓慢空镜头（2-3秒）
2. 场景+人物图 → 生成人物出现动效
3. 剪辑拼接 → 角色从画面深处缓缓走出的流畅效果

> 一次生成做不到这种效果，必须分两步出、剪辑合成。

---

### 7.1 试生成阶段

| 环节 | 说明 |
|------|------|
| 我呈现 | 首镜/首张先出 1 个样本，展示到 output/trial/，标记为 needs_user_review。同时标注该镜头采用的生成策略（仅首帧/首尾帧双约束/两图拼接） |
| 你决策 | 确认质量 acceptable / 需要调参数重试 / 根本性问题退回修改 |
| 写入 | asset version 记录，镜头生成策略标记 |
| 门禁 | 首镜试生成 review 通过 → 才允许批量 |

### 7.2 批量生成阶段

| 环节 | 说明 |
|------|------|
| 我呈现 | 每批 ≤5 镜，逐批生成后展示结果，全部标记为 needs_user_review，批量镜头不可混用不同生成策略 |
| 你决策 | 每批逐镜确认 approved / rejected |
| 写入 | asset version 记录 |
| 门禁 | 当前批次出现 ≥1 镜 rejected → 暂停批量，排查原因（模型/prompt/资产问题）后再恢复 |

---

## Stage 8：Review / Asset Version Gate

目标：决定资产是否能进入下游。

| 环节 | 说明 |
|------|------|
| 我呈现 | 列出所有标记为 needs_user_review 的资产，展示缩略图和状态 |
| 你决策 | 逐项设置状态：approved / rejected / deprecated |
| 写入 | asset_manifest.json + asset version 状态 |
| 门禁 | 只有 approved 可以进入下游 |

---

## Stage 9：交付打包

目标：输出可检查、可交接的项目包。

| 环节 | 说明 |
|------|------|
| 我呈现 | 运行 package_project.py，输出 output/package_manifest.json 和缺失项报告 |
| 你决策 | 确认交付内容完整 |
| 写入 | package_manifest.json |
| 门禁 | 项目文件清单无缺失项 |

---

## Stage 10：后期剪辑

目标：把生成的零散镜头片段拼接成可发布的成品。

输入：全部 approved 视频片段 + 故事板 + 分镜像
输出：`assets/output/` 下的粗剪版、精剪版、配乐版、最终导出文件

### 10.1 筛选与粗剪

| 环节 | 说明 |
|------|------|
| 我呈现 | 列出所有 approved 视频片段，按故事板镜头顺序排列。排除有瑕疵的镜头（同场景同动作保留最好版本，不保留多余素材） |
| 你决策 | 确认镜头清单完整，标记删除有瑕疵或多余的片段 |
| 写入 | 筛选后的剪辑清单（edit_cutlist.json），标注保留/删除 |
| 门禁 | 所有镜头至少保留 1 个可用版本 |

### 10.2 精剪（转场与节奏）

| 环节 | 说明 |
|------|------|
| 我呈现 | 按筛选后镜头顺序拼接粗剪版。检查每对相邻镜头的衔接是否流畅。针对以下三类转场问题给出建议方案：
  - **闪黑转场**：场景切换或情绪转折（如角色晕倒→切换到新场景），时长随氛围调整
  - **叠化转场**：镜头间有卡顿/断裂感（如人物动作不连贯），叠化过渡柔化
  - **硬切**：动作衔接连贯的镜头（如转身、走路），硬切保持节奏紧凑 |
| 你决策 | 确认每对镜头的转场方式，或提出修改 |
| 写入 | 转场方案写入剪辑清单（edit_cutlist.json），标记每对镜头之间的转场类型和时长 |
| 门禁 | 每对相邻镜头都有明确的转场方案 |

### 10.3 配乐与音效

| 环节 | 说明 |
|------|------|
| 我呈现 | 根据故事风格推荐 BGM 方向（如玄幻国风、冷调都市、悬疑等），展示备选音乐类型和氛围说明 |
| 你决策 | 确认 BGM 方向和音效需求 |
| 写入 | BGM 选型写入剪辑清单 |
| 门禁 | 无需门禁，但建议配乐后再做终版导出 |

### 10.4 终版导出：添加后期素材

将推荐渠道的导出参数列出（如 9:16 竖屏、1080p、30fps、H.264，红果/抖音短剧等平台兼容格式）。

所有中文题字、字幕、印章、UI文字——**全部后期合成**，不在生成阶段依赖模型输出。

| 环节 | 说明 |
|------|------|
| 我呈现 | 列出导出参数建议。标记需要后期合成的文字元素清单（题字、字幕、印章等） |
| 你决策 | 确认导出参数和文字方案 |
| 写入 | 最终交付文件清单 |
| 门禁 | 导出文件可播放、无错帧、音频同步 |

---

## 最小成功标准

一个项目至少应有：

- `source/source.md`
- `ctl/project_spec.json`
- `ctl/pipeline_state.json`
- `ctl/provider_gate.json`
- 至少一个 prompt
- 至少一个 review
- `output/package_manifest.json`
- `output/edit_cutlist.json`（剪辑方案文件）
- `output/final.mp4` 或等效格式的最终导出视频

---

## Stage 11：Phase 3 治理层 (v1.1.3+)

目标：把 Stage 0-10 的手动跳作打包成可重复、可验证的端到端流程。

### 11.1 跨集资产继承 (v1.1.3+)

适用于系列剧 / 多集项目，避免从零开始重出资产。

**工具**：`scripts/spec_generator.py`

```powershell
# 从已有项目复制 + 调整 spec
python scripts\spec_generator.py --from <源项目slug> --slug <新项目slug> --inherit C01 --inherit C02 --inherit S01
```

**处理流程**：
1. 读源项目 `ctl/project_spec.json` 复制骨架
2. 读源项目 `ctl/asset_manifest.json` 取指定 asset_id 的最新 approved version
3. 复制 image / prompt 文件到新项目
4. 写 manifest entry 标 `auto_approved=true`
5. 写 `ctl/project_spec.json` 字段加 `inherited_assets` 数组记录来源

| 环节 | 说明 |
|------|------|
| 我呈现 | 列出复制了哪些资产、状态变更为 auto_approved、文件路径 |
| 你决策 | 确认 inherit 清单；调整 spec 字段（title/aspect_ratio/style） |
| 写入 | 新项目 ctl/project_spec.json + ctl/asset_manifest.json + assets/ 复制的 image / prompt |
| 门禁 | spec 验证通过 + manifest 完整性检查 |

### 11.2 一键跑全链 (v1.1.4+)

**工具**：`scripts/orchestrator.py`

```powershell
python scripts\orchestrator.py <项目路径>
```

**9 步顺序**：
1. **validate_project** — 验证项目结构 + spec schema
2. **inherit_assets** — 按 spec.inherited_assets 复制资产到本项目
3. **compile_asset_manifest** — 从 source.md 抽资产清单
4. **compile_*_prompts** — 5 类 prompt 编译 (character/scene/prop/storyboard/shot)
5. **prompt_gate_check** — prompt 合法性检查
6. **unlock_provider_gate** — 解锁 provider_gate
7. **stage7_batch_run** — 批量生成图（出 API 成本）
8. **validate_project** — 复检
9. **report** — 汇总报告

**可选参数**：
- `--only-steps 1,2,3` 只跑前 3 步
- `--start-step 4` 从第 4 步开始
- `--keep-going` 遇错继续（默认停）
- `--no-inherit` 跳过 Step 2
- `--no-generate` 跳过 Step 7
- `--dry-run` 只看不会改

| 环节 | 说明 |
|------|------|
| 我呈现 | 每步输出 exit code / 耗时 / 产出统计 |
| 你决策 | 决定是否调参数重跑某个步骤 |
| 写入 | pipeline_state.json 记录 current_stage |
| 门禁 | 每步 exit=0 才进下一步；非 Step 7 的步骤错误是硬门禁 |

**适用场景**：
- 从零开始的新项目：跳过 Step 2（无 inherit）
- 系列剧新一集：Step 2 inherit 角色/场景，Step 3-7 处理本集特有资产
- 重出某个资产：--start-step 4 + --keep-going 手动控制

### 11.3 错误熔断 + 降级 (v1.1.5+)

orchestrator 默认 `stop on first failure`。连续失败走备选路径：

- **API 编码错**：`¥` / 中文等 GBK 不友好字符 → 已统一替换为 `RMB` / ASCII (v1.1.5)
- **i2i 不可用**：DashScope 全部端点不可用 → B 计划 prompt 注入
- **Step 7 出图失败**：使用 `--no-generate` 跳过，先验证 manifest/prompt/gate 正确


### 11.4 视频生成 Stage 12 (v1.1.8+)

适用：所有 Stage 7 出的图都 approved 后，跑视频。

**工具**：
- `scripts/video_provider.py` — 视频 provider 封装（wan2.6 / wan2.7）
- `scripts/stage8_video_batch.py` — orchestrator Step 8 调的视频批跑

**调用**：

```powershell
# 独立跑（已 approved 6 镜图）
python scripts\stage8_video_batch.py examples\demo_ep01

# 端到端跑（orchestrator Step 8 自动调）
python scripts\orchestrator.py examples\demo_ep01
```

**参数决策**：
- 首选 `wan2.6-i2v`（稳定，未限流）
- 限流时切 `wan2.7-i2v`（备用）
- 同一项目视频可混用（同厂商，无一致性损失）

**门禁**：
- 每镜图必须 approved（status 校验）
- 视频需 user_review 才能进 Stage 9 打包
- 失败熔断：连续 3 失败 / 6/6 视频 403 限流

**参数文档**：`docs/wan26-2-7-i2v-params.md`

**11.2 9 步 → 10 步更新**：在 Step 7 之后加 Step 8 视频生成。


---

## 版本

- **v4.0.8** — Stage 0 伪需求硬约束降级 B 方案：`stage0_rules.py` 9 条规则统一参考值（不分档，flat 单值）+ 5 档时长档位元信息（30/60/90/120/300s）；`check_0_2_to_0_3.py` 4 visual FAIL→WARN（visual_density/core_conflict/hook/metadata 反逻辑修复）+ 6 reference 全 INFO + blocking False（word_count/scene_count/solo_ratio/dialogue_count/shuang_density/hook_density）；端到端验证：测试剧本 90s 集 663 字，Layer2 11 项全 INFO，Layer3 6 项全 INFO
- **v4.0.7** — character_profiles.md n-gram 碎片治本：`adapt_novel.py` 白名单过滤（+91 行：`_load_character_whitelist` + `_filter_characters_by_whitelist` 三段式过滤）+ 6 真名恢复（4 前缀匹配 + 2 强制注入）；character_profiles.md 重建为 design 阶段产物（5 维人设标签富字段版）；责任划分（自渡拍板 B）：adapt_novel.py 归素材提取，富化归 design 阶段
- **v4.0.6** — Stage 0.2 全集骨架生成器：`gen_episode_plan.py`（12.4KB / 219 行）OpenAI SDK + qwen3.7-plus 后端，4 类钩子选 1（hook_suspense/crisis/mystery/twist），不固定集数（5 集软约束），90s 标准集 / 120s 首集或付费点集；5 决策（时长 30s→90s/120s、钩子每集≥3→选 1 类、集数 80→5、首集"只埋钩子不打脸"、adapt_novel 长人名修复）
- **v4.0.16** — 修真支持层：题材自动分类器（scripts/genre_classifier.py 不调 LLM 纯关键词统计）+ EP04-05 修真覆盖稳定性验证（修真覆盖 76/72/60/64/64% 平均 67.2%）
- **v4.0.15** — 修真 FALLBACK 5→20 句 + 修真 positive 词表 237→303 词（源小说反推 66 词：景物+地点+器物+状态+人物，不含动作词）；修真覆盖 76/72/60% 平均 69% 超 v4.0.12b 17 个百分点
- **v4.0.14** — 题材自适应空镜过滤治本：rules/genre_lexicon.json (5.8KB 5题材词表骨架) + scripts/genre_lexicon.py (2.6KB 三接口)；修真正负修真场景词显式收录"神识/识海/元神/丹田/本命法宝"；PSYCH 误杀修真场景从机制上消除
- **v4.0.5** — Stage 0 SOP 修订：0.0 预检（12 项硬门禁）→ 0.1a 全文扫描 + 0.1b 冲突爽点钩子提取 + 0.1c 资产提取（三路并行）→ 反馈门禁 → 0.2 分集规划 → 0.3a 单集剧本 → 0.3b per-episode 资产挑选 → 0.4 视觉化 → 0.5 可生产性审查 → Stage 1
- **v4.0.4** — novel_to_source 缓存层（_assets_cache.json）+ 名称模糊匹配（阈值 0.75）+ story 提取模式
- **v4.0.3** — novel_to_source 默认模型切 qwen3.7-plus（qwen3.5 系列 403 free tier 耗尽）；17 资产定义写入 source.md
- **v4.0.2** — BailianModels 模型清单（28 image+29 chat）入库 common.py；默认 qwen3.5-flash；生成参数记录铁律
- **v4.0.1** — SKILL.md 铁律：每小环节 SOP 自检 + 规则库调阅 + 交互确认（必须贴文件地址）
- **v4.0.0** — 三层资产管线（novel_to_source.py）+ SOP 可视化（compile_sop_html.py）+ Stage 0 beat 标签体系/5 硬门禁重构
- **v3.1** — Stage 0 治本：0.1 拆 0.1a 全文扫描 + 0.1b 素材提取；0.2 反馈门禁分设计规则/生产规则两栏；Stage 0.5 引入 check_producibility.py；orchestrator 加 `--stage0-strict` 模式；6 个 check_*.py 工具化（0.0 预检 / 0.1→0.2 / 0.2→0.3 / 0.3→0.4 / 0.4 视觉化 / 0.5 可生产性）
- **v3.2** — **集中规则模块** `scripts/stage0_rules.py`：9 条规则（字数/视觉化/爽点/钩子/独白/旁白/角色/场景/Stage 0 12 项门禁）爆款实战标杆值集中声明，5 个 check 脚本 import 统一调用，避免各脚本阈值漂移。所有报告带 `rule_version: stage0_rules v3.2.0` + `enabled_rules` 阶段启用规则列表
- **v3.2.3** — Stage 0 算法修正：① 字数算法改为只统计剧本正文（排除 markdown 元信息/格式标记），修复虚高 50%+；② 钩子关键词去掉裸 `？`（原匹配所有问句导致虚高），改为疑问句式组合；③ `check_stage0_readiness.py` 3 处硬编码改走 `readiness_threshold()`；④ `adapt_novel.py` 加 `--phase full-scan/extract` 参数，落地 0.1a/0.1b 拆分；⑤ WORKFLOW.md 设计规则表同步 stage0_rules 阈值
- **v1.1.10** — GBK 治本：`scripts/common.py` 加 `setup_utf8_stdout()` 模块级副作用，36 个 `from scripts.common import` 脚本自动升级 UTF-8 保护
- **v1.1.9** — State Machine + 命名对齐薄壳：新增 `docs/STATE_MACHINE.md`，`scripts/stage3_trial.py` / `scripts/stage7_trial.py` 命名对齐，A+C 选型 6 文档升级
- **v1.1.8** — 视频链路落地：`scripts/video_provider.py` + `scripts/stage8_video_batch.py`，wan2.6 + wan2.7 双方案，orchestrator 加 Step 8

完整历史见 [README.md](./README.md#版本) `## 版本` 章节。

## 参考文档

- `docs/STATE_MACHINE.md` — 工作流状态机（4 状态 + 转换规则 + 失败重试路径）
- `docs/wan26-2-7-i2v-params.md` — 视频生成参数（wan2.6/2.7 双方案 + 9 失败路径记录）
- `docs/paywall-integration.md` — 付费墙集成参考
