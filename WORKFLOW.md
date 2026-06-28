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


## Stage 0：故事与剧本整理（铁律版）

### 总则

所有门禁按优先级执行：**结构FAIL阻塞 > 视觉WARN不阻塞 > 密度参考INFO不拦截**。
用户豁免权始终保留——任何FAIL只要用户说"过"，就过。但必须在检查报告中记录豁免项。

项目的唯一入口是**小说文件**。没有小说不进Stage 0。

---

### Stage 0.0 预检

**目标**：检查小说就绪度。阻塞项不全过不进0.1。

**输入**：小说文件（.txt）

**工具**：
```
python scripts/check_stage0_readiness.py <小说文件>
```

**检查项（13项，前10项阻塞，后3项警告）**：

| # | 项 | 标准 | 阻塞？ |
|---|-----|------|--------|
| 1 | 小说字数 | ≥10,000字 | 阻塞 |
| 2 | 章节数 | ≥3章 | 阻塞 |
| 3 | 文本编码 | UTF-8干净无BOM | 阻塞 |
| 4 | 频段确认 | project_spec.genre.freq已填 + freq_reviewed=true | 阻塞 |
| 5 | 调性确认 | project_spec.genre.narrative_tone.user_confirmed=true | 阻塞 |
| 6 | **基底确认** | **project_spec.style_baseline已填13套基底ID之一** | **阻塞** |
| 7 | 主要角色 | 已提取≥3个主要角色 | 阻塞 |
| 8 | 核心冲突 | analysis_report.md含核心冲突 | 阻塞 |
| 9 | 爽点清单 | ≥3个爽点 | 阻塞 |
| 10 | 钩子清单 | ≥2个钩子 | 阻塞 |
| 11 | 视觉化密度 | 素材报告含视觉化场景描述 | 警告 |
| 12 | 高张力场景 | ≥3处可视觉化场景 | 警告 |
| 13 | 主技法 | narrative.technique已指定 | 警告 |

**基底 13 套清单**（选 1 套写 `project_spec.style_baseline`）：

```bash
python scripts/style_baseline.py list
```

**门禁输出**：`source/_check_0_0.json`
**门禁判据**：阻塞项全部通过 → 进0.1。警告项不阻塞但必须汇报给用户。

---

### 0.1a 全文扫描

**目标**：扫完整小说，定位高潮段、冲突主线、节奏落点。**手里没地图不走路**。

**输入**：完整小说文件

**输出**：
- `source/_full_scan.md`（章节结构 + 3-5个高潮段定位）
- `source/_conflict_map.md`（核心冲突1-2个 + 副线1-2个）
- `source/_pacing_plan.md`（每集落在哪个高潮段）

**工具**：
```
python scripts/adapt_novel.py <小说文件> --phase full-scan
```

**门禁**：≥3个高潮段 + ≥2个冲突 + 每集在pacing_plan中有对应高潮段 → 输出`source/_check_0_1a.json`

---

### 0.1b 素材提取（在0.1a基础上）

**目标**：从0.1a定位的高潮段中选点——爽点、钩子、高张力片段。

**输入**：0.1a产出的_full_scan.md / _conflict_map.md / _pacing_plan.md

**输出**：
- `source/analysis_report.md`（核心冲突/爽点/钩子/高张力 + 删除建议）
- `source/character_profiles.md`（角色设定，≥3人，含关系）
- `source/scene_tension_map`（高张力场景分布图）

**工具**：
```
python scripts/adapt_novel.py <小说文件> --phase extract
```

**门禁输出**：`source/_check_0_1b.json`

---

### 0.1c 全量资产提取（与0.1a/0.1b并行）

**目标**：从小说中提取全量角色/场景/道具的视觉定义。提取是**全量**——小说里出现过的都收，不判断"是否主线"。

**输入**：完整小说文件

**输出**：
- `source/source.md`（asset节：角色/场景/道具的可读Markdown块）
- `source/_assets_cache.json`（缓存，重跑不丢人工修订）

**工具**：
```
python scripts/novel_to_source.py <小说文件> --project <项目目录>
```

**门禁**：source.md资产节存在 + 资产数≥3角色 + ≥3场景 + ≥3道具 → 纳入0.1→0.2门禁一并检查

---

### 0.1→0.2 反馈门禁（素材充分性）

素材提取完成后、进入分集规划前，检查素材是否足够撑起全剧：

| 检查项 | 标准 | 结果 |
|--------|------|------|
| 核心冲突 | ≥2个明确冲突（主线+副线） | ✓/✗ |
| 爽点密度 | 爽点数≥总集数×0.3 | ✓/✗ |
| 钩子数量 | 钩子数≥总集数×0.5 | ✓/✗ |
| 高张力片段 | ≥3处可视觉化的高潮场景 | ✓/✗ |
| 角色阵容 | 主角+对手+配角≥3人，关系明确 | ✓/✗ |
| 频段确认 | genre.freq已填+freq_reviewed=true | ✓/✗ |
| 调性确认 | genre.narrative_tone已填+user_confirmed=true | ✓/✗ |

**门禁**：核心冲突/角色阵容/频段/调性任一不过 → 退回0.1补充。其余 ✗ 建议（合并集数或补充素材）但不阻塞。

**工具**：
```
python scripts/check_0_1_to_0_2.py --project <项目目录>
```

---

### 0.2 分集规划

**目标**：用0.1提取的冲突/爽点/钩子重构故事线，不是按小说章节分集。

**输出**：`source/episode_plan.md`（分集目录，含标题/核心冲突与爽点/钩子/付费卡点/情绪曲线分配）

**门禁**：用户确认分集结构和情绪曲线。每集必须基于提取素材而非小说原文段落。

---

### 0.2→0.3 三层校验

**三层体系（v4.0）**：第一层FAIL阻塞 / 第二层WARN不阻塞 / 第三层INFO不拦截。

### 第一层 结构骨架校验（FAIL阻塞）

| # | 检查项 | 标准 |
|---|--------|------|
| 1 | 场景数 | 30s集≤3，90s集≤6 |
| 2 | beat标签完备 | 每镜有[beat:标签名]，标签来自枚举表 |
| 3 | 来源章节引用 | 每镜有来源章节标记（CH1-CHxx） |
| 4 | 转场 | 无连续两镜同场景 |
| 5 | 场景名 | 场景名必须来自asset清单，不自创 |
| 6 | 打脸循环体（男频修真专属） | 三段式：低估→打脸→震惊，非此题材跳过 |
| 7 | 反转/揭露标签 | 含"反转""真相""真面目""竟然"等关键词的镜头补contrast/reversal |
| 8 | 角色切换 | 同场景同角色连续≤3镜 |

**beat标签枚举表（`config/beat_tags_enum.json` 统一配置，LLM不准自创）**：

开篇组：opening 系（冲突/奇观/震惊/神秘/信息/动作/情绪/反转）— 第一个镜头必选1
叙事组：推进 / contrast / reversal / reveal — 中段按剧情标注
高潮组：climax — 高潮段落
钩子组：hook 系（悬念/危机/神秘/反转/震惊/信息/情绪/揭露/悲剧/结尾）— 最后一个镜头必选1

### 第二层 视觉可拍性校验（WARN不阻塞）

同镜角色数≤2 / ❌等级动作已改写 / ⚠️等级动作有拆解 / 运镜复杂度中等 / 关键物理交互已规避 / 空镜率达标

### 第三层 节奏密度参考（INFO不拦截）

字数(30s≤700) / 场景数 / 台词数 / 独白占比(按技法分档) / 旁白占比 / 爽点密度≥3 / 钩子密度≥7

**门禁**：第一层 ✗ → 退回0.2。第二层第三层 ✗ 写入_source/_production_risks.json供0.5复查。

**工具**：
```
python scripts/beat_tags.py --project <项目目录> --episode NN
python scripts/check_0_2_to_0_3.py --project <项目目录> --episode NN
```

---

### 0.3a 单集剧本写作

**目标**：用0.1提取的素材重构剧情，不是翻译小说段落。

**输入**：episode_plan.md + source.md资产定义

**输出**：`episodes/第NN集.md`（含镜头/动作/台词/beat标签）

**工具**：
```
python scripts/write_episode_from_design.py --project <项目目录> --episode NN
```

**剧本格式铁律**：
- 每镜以 `### SHNN_NN（起秒-止秒）[beat:标签名]` 开头
- 动作行以 `▲(景别)` 开头
- 对白行以 `角色名：` 开头
- 元信息表用 `> 字段名: 值` blockquote格式
- 字数 ≤700（30s）/ ≤1500（90s）
- 台词数 ≤5句（标准集）/ ≤8句（对话密集集）
- ❌等级动作（点燃/爆炸/飞行/瞬移等）不出现
- 集尾必须有钩子

---

### 0.3b per-episode资产挑选

**目标**：从source.md全量资产中grep该集实际出场的asset_id。不产生新资产，只做挑选。

**输入**：
- `source/source.md`（0.1c产出）
- `episodes/第NN集.md`（0.3a产出）

**输出**：`episodes/manifest/epNN_assets.json`（该集asset_id列表）

**匹配规则**：双向子串匹配（角色名/场景名/道具名 vs 剧本全文），名字精确匹配优先，子串匹配fallback。

**门禁**：manifest至少1角色+1场景+1道具 → 进0.4

**工具**：
```
python scripts/per_episode_assets.py --project <项目目录> --episode NN
```

---

### 0.3→0.4 反馈门禁（剧本质量自检）

**9项检查**：

| # | 检查项 | 标准 |
|---|--------|------|
| 1 | 无原文照搬 | 剧本是重构的，非原文段落 |
| 2 | 独角戏比例 | ≤20%（按技法分档：内驱式≤100%/对话式≤30%/能力展示≤60%/递进≤40%） |
| 3 | ❌等级动作 | 已全部改写（无火焰/爆炸/飞行/瞬移/多人同步） |
| 4 | ⚠️等级动作 | 有拆解方案或已降低难度 |
| 5 | 台词压缩 | ≤5句（悬疑≤8句），总字数≤700字 |
| 6 | 时间线自洽 | 道具符合角色在当前时间点拥有的范围 |
| 7 | 场景数 | 与episode_plan一致（≤3/30s，≤6/90s） |
| 8 | 源素材铁律 | 核心剧情来自原文，无新增角色/事件/冲突/伏笔 |
| 9 | 空镜率 | 按主技法阈值（情绪段落化≥20%/能力展示≥15%/反转堆叠≥30%） |

**门禁**：❌等级动作出现 → 退回。其余≥3个✗ → 退回。连续2次不通过 → 暂停人工介入。

**工具**：
```
python scripts/check_0_3_to_0_4.py --project <项目目录> --episode NN
```

---

### 0.4 视觉化检查（Show Don't Tell）

**目标**：5维度评分，确保剧本有画面感不是聊天记录。

**5维度**：

| # | 维度 | 标准 |
|---|------|------|
| 1 | 角色可视化 | 每场景有明确角色在场，所有角色有▲(动作描述) |
| 2 | 场景可视化 | 所有场景名来自asset清单，不自创 |
| 3 | 道具可视化 | 剧本中出现的道具在asset清单中有对应 |
| 4 | 镜头语言 | 景别分布≥3种（CU/MS/WS等），不自循环一种景别 |
| 5 | 动作可视化 | 没有▲()描述的镜头=空镜头，空镜头必须≤阈值 |

**评分规则**：每维度20分满分，空镜头率超标扣分，角色数超标扣分。
通过标准：≥80/100。用户可豁免。

**工具**：
```
python scripts/check_0_4_visual.py --project <项目目录>
```

---

### 0.5 可生产性审查

**目标**：逐镜审查生产可行性——这镜AI能拍吗？

**4维度**：

| # | 维度 | 标准 |
|---|------|------|
| 1 | 资产清单就位 | manifest存在且含角色/场景/道具 |
| 2 | 逐镜生产可行 | 无❌动作，同场景角色数≤4，⚠️动作注明 |
| 3 | 对白生产性 | 对白数≤10（生产上合理上限） |
| 4 | 集时长自洽 | 镜头时间轴覆盖整个集时长 |

**门禁**：全部PASS → 进0.6。FAIL → 退回0.3。

**工具**：
```
python scripts/check_producibility.py --project <项目目录> --episode NN
```

---

### 0.6 最终输出

**目标**：整合所有产出到`source/source.md`，六项齐全。

**六项内容**：
1. 角色列表（6项/角色：年龄/职业/服装/配饰/性格/视觉锚点）
2. 场景列表（5项/场景：时间/氛围/核心元素/色调/unverified标记）
3. 道具列表（4项/道具：归属/作用/外观/unverified标记）
4. 情绪曲线（10集，每集核心冲突/情绪强度/beat路径）
5. 分镜候选（每集2-3个关键镜头：SH编号+动作描述第一句）
6. 视觉风格（一句话风格定义）

**规则**：角色/场景/道具只能来自剧本或用户明确补充。不加剧本没有的东西。

---

### 全流程门禁汇总速查

| 门禁点 | 检查什么 | 不过怎么办 |
|--------|----------|-----------|
| 0.0 | 小说就绪度（12项） | 补小说/补project_spec |
| 0.1a | 高潮段≥3+冲突≥2 | 重跑0.1a |
| 0.1b | 素材充分性 | 重跑0.1b |
| 0.1→0.2 | 7项素材充分性 | 退0.1补充 |
| 0.2→0.3 | 三层：结构FAIL/视觉WARN/密度INFO | 退0.2改剧本 |
| 0.3→0.4 | 9项剧本质量自检 | 退0.3改写 |
| 0.4 | 视觉化评分≥80/100 | 退0.3或用户豁免 |
| 0.5 | 可生产性4维度全PASS | 退0.3或用户豁免 |

**豁免权**：用户可在任何门禁点豁免FAIL，但必须在检查报告中记录。
**不改了** = 正式豁免。标记在对应_check_N.json的豁免字段中。

---

## Stage 1：项目初始化 + 初评

目标：建立标准目录、状态文件和 Gate 文件，同时完成项目初评（成本/模型/风格/市场/风险）。

> **设计变更说明（v4.0.19）**：原 Stage -1 立项评估已合并到本 Stage。项目都开始改编小说了，不存在"要不要做"的问题——初评是帮定位的雷达，不是卡流程的闸。初评项不阻塞生产流程，但评估结论会写入 project_spec.json 供 Stage 12 数据复盘回照。

### 1.A 项目初始化

| 环节 | 说明 |
|------|------|
| 我呈现 | 运行 init_project.py，展示创建的项目骨架和文件清单 |
| 你决策 | 确认项目名称和目录位置 |
| 写入 | source/source.md + ctl/project_spec.json + ctl/pipeline_state.json + ctl/provider_gate.json + 目录结构 |
| 门禁 | 文件结构创建成功，validate_project.py 通过 |

### 1.B 初评：成本估算

| 环节 | 说明 |
|------|------|
| 我呈现 | 按总镜头数和单次生成成本（约2-3元/视频，0.1-0.3元/图）算出总预算范围，加上预估重出率，给出预算红线和推荐预留 |
| 你决策 | 确认预算上限 X 元，或提出调整要求 |
| 写入 | 确认结果写入 project_spec.budget（total_budget_yuan, user_approved） |
| 说明 | 初评项，不阻塞生产。预算超支时预警但不强制停线 |

### 1.C 初评：模型能力审计

| 环节 | 说明 |
|------|------|
| 我呈现 | 列出候选图像模型和视频模型。用同一 prompt 出 3-5 张 test shot，对比每模型的风格吻合度、角色一致性、动作可实现性、单张成本。展示对比表格 |
| 你决策 | 选择 1 个图像主力模型和 1 个视频主力模型 |
| 写入 | 选择结果写入 project_spec.model_selection（image_model, video_model, benchmark_notes） |
| 说明 | 初评项。模型可在生产过程中迭代更换，但每次更换需重出所有依赖资产 |

### 1.D 初评：角色一致性路线选择

**两条路线，项目启动时选其一：**

| 路线 | 状态 | 用在哪 | 特点 |
|------|------|--------|------|
| i2i（图生图） | 主力 | 精品管线、角色一致性要求高的项目 | 用已 approved 角色图/场景图作为参考图再生成。非 pro 模型（如 wan2.7-image）质量稳定，但依赖固定底图。每角色需备3张以上参考图（正/侧/3/4角） |
| prompt_based（纯文生图） | 备用/快速管线 | 素材不足或周期短的项目 | 靠定妆三件套（Headshot/Costume/Accessory）的精确关键词驱动。角色一致性波动风险高，需人工审查崩脸/性转 |

选择结果写入 project_spec.character_consistency_path（i2i / prompt_based）。

### 1.E 初评：风格锚点定义与锁定

| 环节 | 说明 |
|------|------|
| 我呈现 | 用已选模型出 2-3 张风格 test shot（至少覆盖 1 角色 + 1 场景），展示效果图 |
| 你决策 | 从 test shot 中选择并锁定风格；或要求调整方向后重出；锁定后不可单独变更，变更则退回产线重出所有资产 |
| 写入 | 锁定结果写入 project_spec.style_anchor（description, keywords, test_shot_files, user_approved, locked=true, lock_date=now） |
| 说明 | 初评项。风格锚点锁定后建议尽快出图验证，长时间不锁定会增加后期返工风险 |

### 1.F 初评：市场竞争力评估

目标：判断这个题材有没有爆款潜力，避免在饱和赛道白费力气。

| 环节 | 说明 |
|------|------|
| 我呈现 | 展示赛道竞争热度分析、人群匹配度、差异化空间、爆款潜力预估 |
| 你决策 | 确认题材有竞争力，或提出方向调整 |
| 写入 | 评估结果写入 project_spec.market_position（niche, differentiation, hot_ranking, user_approved） |
| 说明 | 初评项。市场评估结论供 Stage 12 数据复盘对照，不阻塞生产 |

### 1.G 初评：原有评估

| 环节 | 说明 |
|------|------|
| 我呈现 | 展示题材合规结论、平台适配分析、目标受众画像、风险清单 |
| 你决策 | 确认项目可行或提出顾虑 |
| 写入 | 评估结果写入 project_spec.status（draft / approved）, risks 字段 |
| 说明 | 初评项。合规风险标记后跟踪，不阻塞生产 |

### 1.H 初评总结

初评六项（1.B-1.G）完成后，project_spec.json 应包含完整的初评数据。这些数据不是门禁，是 Stage 12 数据复盘的基准线——发布后拿真实市场反馈回来一一对照，迭代评估模型准确率。

初评项中花钱的（模型审计 test shot、风格锚点 test shot）可以在进入 Stage 3 出图前再执行，不强制前置。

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

## Stage 12：数据复盘

目标：项目发布后，拿真实市场反馈回照 Stage 1 初评，迭代评估模型准确率。

输入：Stage 1 初评报告（project_spec.json 中的 budget / model_selection / market_position / style_anchor / risks 字段）+ 发布后真实数据（播放量、完播率、互动数据、用户反馈）
输出：`ctl/retrospective.json`（复盘报告，含逐项对照结论和校准建议）

### 12.1 数据收集

| 环节 | 说明 |
|------|------|
| 我呈现 | 汇总发布平台数据：播放量、完播率、点赞/收藏/转发、评论区关键词、用户画像分布 |
| 你决策 | 确认数据采集周期（如发布后 7 天 / 30 天），补充定性反馈 |
| 写入 | 原始数据存入 `output/analytics_raw.json` |
| 说明 | 数据来源包括平台后台、第三方工具、评论区人工抽样 |

### 12.2 逐项对照

将 Stage 1 六项初评与真实结果逐一对比：

| 对照项 | 初评内容 | 真实结果 | 偏差分析 |
|--------|----------|----------|----------|
| 成本估算 | 预算 X 元 | 实际花费 Y 元 | 超支/节约原因 |
| 模型选择 | 选了 A 模型 | 出图成功率/废片率 | 模型是否合适 |
| 角色一致性路线 | i2i / prompt_based | 崩脸率/返工率 | 路线是否选对 |
| 风格锚点 | 锁定风格描述 | 用户反馈/调性匹配度 | 风格是否命中受众 |
| 市场评估 | 竞争热度/差异化空间 | 实际播放量/同类对比 | 评估是否准确 |
| 原有评估 | 合规/平台/受众/风险 | 实际表现 | 风险是否兑现 |

### 12.3 校准结论

| 环节 | 说明 |
|------|------|
| 我呈现 | 基于逐项对照，输出校准建议：哪些初评维度权重需调整、哪些评估方法需改进、哪些阈值需修正 |
| 你决策 | 确认校准方向，决定是否更新评估模板 |
| 写入 | `ctl/retrospective.json`（含逐项偏差、校准建议、评估模型版本号） |
| 说明 | 校准结论累计跨项目迭代——第一个项目的复盘结论影响第二个项目的初评模型，形成闭环 |

### 12.4 闭环说明

数据复盘是整个 SOP 的反馈闭环。Stage 1 初评 → Stage 0-11 生产 → Stage 12 复盘 → 下一项目 Stage 1 初评（已校准）。每一轮项目的初评准确率应当高于上一轮。如果连续两个项目某维度偏差方向一致，说明评估模型在该维度有系统性偏差，需修正评估方法本身。

| 环节 | 说明 |
|------|------|
| 我呈现 | 展示复盘报告摘要，标注高偏差项 |
| 你决策 | 确认校准方向，拍板是否更新评估模板 |
| 写入 | retrospective.json + 评估模板更新记录 |
| 门禁 | 无阻塞门禁。复盘是改进工具不是审批环节 |

---

## 版本

- **v4.0.32** — 基底注入修复（3 模板+4 脚本+LLM 抽维度）：3 模板末尾加 6 占位符（style_prefix/scene_supplement/style_suffix/global_suffix/style_negative/global_negative_anti_conflict）+ 修真硬编码 → 变量化（修真题材 → {genre}；"做序号和文字" → "仅用数字 1-6 无文字编号"）+ `load_style_baseline_kwargs()` 注入 6 kwargs + prop LLM 抽 4 维度（材质/造型/锚点/环境，治"破麻袋"）。P01 荷包治本成功。**v4 停更声明**：后续问题迁 v5.0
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
