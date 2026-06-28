# Toonflow 源码提取（v5.0 设计输入）

> 来源：D:\Desktop\toonflow-app\data\skills\art_skills\
> 提取日期：2026-06-27
> 用途：v5.0 一站式漫剧工具的"提示词工程"子系统设计输入
> 说明：本文档为研究笔记，所有 prompt 字段和约束规则已抽出，**v5.0 实现必须独立重写，不复制原文件**

---

## 1. 体系总览

Toonflow `art_skills` 是一套**二维矩阵**：行 = 美术基底，列 = 资产类型。

### 1.1 美术基底（11 套）

| 编号 | 名称 | 维度（二维化） |
|------|------|----------------|
| A1 | 2D_90s_japanese_anime | 2D / 90年代日系动漫 |
| A2 | 2D_chinese_guofeng | 2D / 国风 |
| A3 | 2D_flat_design | 2D / 扁平设计 |
| A4 | 2D_mature_urban_romance | 2D / 都市言情 |
| A5 | 3D_anime_render | 3D / 动漫渲染 |
| A6 | 3D_chinese_traditional | 3D / 国风传统 |
| A7 | 3D_clay_stopmotion | 3D / 黏土定格 |
| A8 | 3D_guofeng_cyber | 3D / 国风赛博 |
| A9 | realpeople_ancient_chinese | 真人 / 古装 |
| A10 | realpeople_modern_city | 真人 / 都市 |
| A11 | realpeople_urban_modern | 真人 / 现代都市 |

> **v4.0.22 你有 13 套，但 Toonflow 是 11 套——toonflow 没覆盖：3D Pixar/迪士尼/欧美卡通/黏土等少数案例**

### 1.2 资产类型（5 列 + 1）

| 编号 | 文件 | 用途 |
|------|------|------|
| C1 | art_character.md | 角色基础形象（4 视图） |
| C2 | art_character_derivative.md | 角色衍生（服化/情绪/场景） |
| P1 | art_prop.md | 道具基础（4 宫格） |
| P2 | art_prop_derivative.md | 道具衍生（场景中） |
| S1 | art_scene.md | 场景基础（主视图） |
| S2 | art_scene_derivative.md | 场景衍生（多角度） |
| V1 | art_storyboard_video.md | 分镜视频 prompt |

**共 11 × 7 = 77 个 prompt 模板。** Toonflow 把所有模板写成 Markdown，通过 `name/description/metaData` 头部做注册。

---

## 2. 通用结构（每个 art_*.md 都遵循）

```markdown
---
name: <id>
description: <一句话>
metaData: art_skills
---

# 标题

## 一、<原则>
## 二、<基础约束>
## 三、<分类与美学约束>
## 四、<多角度设定图规范>     ← 视图规范
## 五、<材质/风格渲染约束>     ← 可选
## 六、<提示词模板>            ← 可填空
## 七、<约束规则>
   ### 必守 (R1-Rn)
   ### 严禁 (X1-Xn)
```

**v5.0 设计映射**：
- "原则" → `principles[]` 数组
- "基础约束" → `constraints[]` 数组（每条带 `dimension/rule/prompt_fragment`）
- "视图规范" → `view_definitions[]`（left/right/top/bottom + angle + requirement + prompt_fragment）
- "提示词模板" → `template_string`（含 `{}` 占位符）
- "必守/严禁" → `rules.required[]` / `rules.forbidden[]`（每条带 `id/rule`）

---

## 3. 角色约束手册（以 3D_chinese_traditional 为样本）

### 3.1 9 大节

| 节 | 内容 | v5.0 字段 |
|----|------|-----------|
| 一 | 基础形象原则（4 条） | `principles[]` |
| 二 | 面容约束（1 表） | `constraints.facial` |
| 三 | 肤感约束（按性别 2 表） | `constraints.skin.{male,female}` |
| 四 | 体型约束（按性别 2 表） | `constraints.body.{male,female}` |
| 五 | 基础发型约束（按性别 2 表） | `constraints.hair.{male,female}` |
| 六 | 基础服装约束（按性别 2 条规则） | `constraints.costume.{male,female}` |
| 七 | 四视图设定图规范 | `view_definitions[]` (4 个 view) |
| 八 | 提示词模板 | `template_string` |
| 九 | 约束规则（R1-R8 / X1-X8） | `rules.required[]` / `rules.forbidden[]` |

### 3.2 视图定义（结构化）

```yaml
view_definitions:
  - position: 左一
    name: 人像特写
    angle: 正面平视
    frame: 头顶至锁骨
    requirement: 从头顶到锁骨完整展示，面部占60%+，五官清晰
    prompt_fragment: "portrait closeup、face detail"
  - position: 左二
    name: 正视图
    angle: 正面 0°
    frame: 全身立像
    requirement: 面对镜头、双臂自然、从头顶到脚底完整展示
    prompt_fragment: "front view、full body"
  - position: 右二
    name: 侧视图
    angle: 右侧 90°
    frame: 全身立像
    requirement: 纯侧面轮廓清晰、从头顶到脚底完整展示
    prompt_fragment: "side view、profile、full body"
  - position: 右一
    name: 后视图
    angle: 后方 180°
    frame: 全身立像
    requirement: 后脑/背部/发尾/脚部清晰、从头顶到脚底完整展示
    prompt_fragment: "back view、rear view、full body"
```

### 3.3 画面规范（背景/光线/比例）

| 项 | 约束 |
|----|------|
| 布局 | 同一画面从左至右并排四视图 |
| 背景 | 素灰纯色 #B8B8B8 |
| 站姿 | 自然站立、双脚平行微分、双臂自然下垂 |
| 全身展示 | 全身立像必须从头顶到脚底完整入画，严禁裁切 |
| 特写展示 | 人像特写必须从头顶到锁骨完整入画，严禁裁切 |
| 表情 | 中性微表情，符合角色气质 |
| 光线 | 均匀柔光，前方主光 + 双侧补光，无硬阴影 |
| 一致性 | 四视图的肤色/体型/发型/面容/基础服装完全一致 |
| 画面比例 | 建议 4:1 或 3:1 |

### 3.4 模板示例（精简）

```
{性别}角色四视图设定图，3D渲染风格，高精度建模，PBR材质，国风3D，电影级光影，
character design sheet, character turnaround,
{角色描述对应的五官特征 - 由角色描述自然推导}, {整体气质}, 素颜状态,
{肤色}, PBR材质渲染, 3D渲染通透质感, 高精度建模, 光影层次丰富,
{身高描述, 如:165cm tall, tall elegant woman}, {头身比, 如:7 heads tall proportion}, {身材描述}, {体态描述},
{发色}{发长}, 高精度发丝清晰, {基础造型}, 无发饰,
（女性: 素色古装长裙 / 男性: 素色古装长衫）, 基础色, 无花纹装饰,
同一画面左至右并排：人像特写+正视图+侧视图+后视图,
人像特写从头顶到锁骨完整展示, 不裁切头顶, head to collarbone complete,
全身立像从头顶到脚底完整展示, full body head to toe, 不裁切头顶和脚部,
自然站立, 素灰纯色背景, 均匀柔光, 无硬阴影,
四视图一致性, 3D古风建模清晰, 高精度建模清晰,
图中不要有任何文字
```

### 3.5 必守 / 严禁（部分）

| 编号 | 规则 | v5.0 用途 |
|------|------|-----------|
| R1 | 必须为「素颜状态」 | 检查 prompt 含 "素颜" |
| R2 | 必须声明基础服装 | 检查 prompt 含 "素色古装长裙/长衫" |
| R3 | 必须声明「无发饰、无配饰」 | 检查 prompt 含 "无发饰" |
| R4 | 必须指定「素灰纯色背景」 | 检查 prompt 含 "#B8B8B8" |
| R5 | 必须指定「四视图一致性」 | 检查 prompt 含 "四视图一致性" |
| R6 | 全身立像必须从头顶到脚底完整展示 | 检查 prompt 含 "full body head to toe" |
| X1 | 基础服装以外的任何服装/配饰/妆容 | negative 加 |
| X2 | 正顶硬光/正底光/冷色光 | negative 加 |
| X5 | 夸张表情/动态姿势 | negative 加 |

---

## 4. 场景约束手册（以 3D_chinese_traditional 为样本）

### 4.1 8 维空间规范（核心）

| 维度 | 室内约束 | 室外约束 |
|------|----------|----------|
| 风格 | 古代{朝代}风格 | {场景}，{季节}，{时间} |
| 材质 | 檀木家具、玉石屏风、绢纱帷幔 | — |
| 色调 | 中国传统色调 + 月白纱幔 + 朱红木漆 | — |
| 纵深 | 前/中/后景层次 | 前景/中景/后景 |
| 质感 | 木纹/布料垂感/瓷器光泽可辨 | — |
| 光照 | 自然光源为主（窗光/烛光），体积光 | 自然光为唯一光源 |
| 镜头感 | 景深虚化、镜头暗角、色散微痕 | 景深虚化、镜头暗角、色散、光斑散景 |
| 瑕疵感 | 木面有使用痕迹、石面有风化纹、布料有自然褶皱 | 石面青苔/风化、木面开裂/包浆、瓦片残缺/苔痕 |

**v5.0 设计映射**：8 维作为 `SceneSpaceSpec` struct 的 8 个字段。

### 4.2 季节色调映射

| 季节 | 主色调 | 辅色调 | 提示词 |
|------|--------|--------|--------|
| 春 | 青绿 + 朱红 | 月白、藤黄 | 春色青翠、桃花灼灼 |
| 夏 | 青绿 + 靛蓝 | 月白、青绿 | 夏荷碧绿、浓荫蔽日 |
| 秋 | 赭石 + 金黄 | 朱红、赭石 | 秋枫赤红、金叶飘零 |
| 冬 | 月白 + 靛蓝 | 墨黑、青绿 | 冬雪素白、枯枝霜挂 |

### 4.3 主视图规范

| 项 | 约束 |
|----|------|
| 布局 | **单画面（非拼图、非多视图、非分屏）** |
| 人物 | **严禁出现任何人物、人影、人体轮廓** |
| 一致性 | 风格/材质/色调/光线统一 |
| 光线 | 单一光源逻辑，光影方向一致 |
| 画面比例 | 默认 16:9 |

### 4.4 关键硬规则（X 系列摘录）

- X5: 严禁出现任何人物、人影、人体轮廓 → **v5.0 scene 必须 negative 加 "no people, no characters, no human figures"**
- X4: 复杂场景背景必须为纯色（对 character 而言）→ **v5.0 character 必须 #B8B8B8 纯灰**

---

## 5. 道具约束手册（以 3D_chinese_traditional 为样本）

### 5.1 6 类分类

| 类别 | 类型示例 | 提示词模板 |
|------|----------|------------|
| 兵器类 | 剑/刀/弓/枪/扇 | 古风{兵器}，精钢锻造，雕花精致 |
| 饰品类 | 簪/钗/璎珞/玉佩/手镯/耳坠 | 古风{饰品}，{材质}，工艺精细，精雕细琢 |
| 生活器物类 | 茶具/酒具/香炉/棋盘/书卷/灯笼 | 古风{器物}，{材质}质感，纹理清晰 |
| 信物/关键道具类 | 信物/令牌/卷轴/药瓶/玉印 | 古风{道具}，{材质}，{状态}，独特造型 |

**v5.0 设计映射**：`PropCategory` enum。

### 5.2 4 道防线

| 编号 | 严禁 |
|------|------|
| X1 | 复杂场景背景 |
| X2 | 道具与人物同画面（本环节为纯道具图） |
| X3 | 出现任何人物形象，包括全身、半身、局部（手、手指、手臂等肢体） |
| X4 | 道具处于被持有、握持、佩戴、使用中的状态 |
| X5 | 出现暗示人物存在的元素（如手持痕迹、佩戴视角、使用姿态） |

**v5.0 设计映射**：`PropRules.forbidden[]` 数组 + prompt negative 自动注入。

### 5.3 多角度设定图（4 宫格 2×2）

| 位置 | 视图 | 角度 | 要求 |
|------|------|------|------|
| 左上 | 正面图 | 0° | 道具完整正面形态 |
| 右上 | 侧面图 | 90° | 厚度/轮廓/结构清晰 |
| 左下 | 背面图 | 180° | 道具背部结构/装饰 |
| 右下 | 细节特写 | 局部放大 | 材质纹理/工艺细节 |

---

## 6. 二维矩阵结构（v5.0 重写方案）

Toonflow 用 11×7 = 77 个文件实现矩阵。**v5.0 不重蹈覆辙**——用单一 JSON 表达：

```json
{
  "matrix_version": "5.0.0",
  "baselines": {
    "3D_chinese_traditional": {
      "id": "3D_chinese_traditional",
      "display_name": "3D 国风传统",
      "category": "3D",
      "subcategory": "国风",
      "color_palette": [...],
      "mood_keywords": [...],
      "render_specs": {...}
    },
    ...
  },
  "asset_types": ["character", "character_derivative", "prop", "prop_derivative", "scene", "scene_derivative", "storyboard_video"],
  "prompts": {
    "3D_chinese_traditional::character": {
      "principles": [...],
      "constraints": {
        "facial": [...],
        "skin": {"male": [...], "female": [...]},
        ...
      },
      "view_definitions": [...],
      "template": "...",
      "rules": {
        "required": [{"id": "R1", "rule": "..."}],
        "forbidden": [{"id": "X1", "rule": "..."}]
      }
    },
    ...
  }
}
```

**关键设计决策**：
1. **77 文件 → 1 JSON**（启动时一次加载，运行时 O(1) 查找）
2. **每条约束自带 `prompt_fragment`**（直接拼接，无需后处理）
3. **rules.required / rules.forbidden** 在 prompt 编译时**自动检查 + 注入 negative**

---

## 7. v4.0.x vs Toonflow 差距对照

| 维度 | v4.0.22 你有 | Toonflow 有 | 差距 |
|------|---------------|--------------|------|
| 美术基底数量 | 13 套（散在 6 文档） | 11 套（结构化） | **要合并：14 套统一 JSON 化** |
| 单基底提示词长度 | 800-1500 字 | 2000-3500 字（结构化） | **Toonflow 更详尽** |
| 必守/严禁硬规则 | 散在 stage0_rules.py | 每个模板独立 R/X 表 | **Toonflow 更工程化** |
| 视图规范 | 自由描述 | 结构化 position/angle/frame/requirement | **Toonflow 可机器解析** |
| 季节色调映射 | 无 | 4 季 × 主色/辅色/提示词 | **v5.0 必加** |
| 8 维空间规范 | 你有 6 维（facial/lighting/composition/...） | 8 维（风格/材质/色调/纵深/质感/光照/镜头感/瑕疵感） | **v5.0 用 Toonflow 8 维** |
| 6 类道具分类 | 1 类（统一） | 6 类（兵器/饰品/生活器物/信物/...） | **v5.0 必加** |
| 4 道防线（X1-X5） | 1 条 negative | 5 条 X 规则 | **v5.0 必加** |
| 衍生图规范 | 无 | character_derivative / prop_derivative / scene_derivative 三类 | **v5.0 必加** |
| 分镜视频模板 | 有但简单 | 独立 art_storyboard_video.md | **v5.0 沿用** |

**结论**：Toonflow 比 v4.0.22 **精细 3-5 倍**。**v5.0 把 Toonflow 11 套基底全量重写为 JSON 矩阵**。

---

## 8. v5.0 落地路线（2 周内）

### Week 1 Day 1-2
- 重写 `art_skills_matrix.json`（11 套 × 7 资产 = 77 条 prompt 字段，全部独立重写）
- Go `internal/artmatrix/` 包：JSON 解析 + 提示词编译（占位符替换 + 维度拼接）
- 单元测试：每个基底 × 每个资产类型，编译出 prompt 长度 / 必守规则数 / 严禁规则数

### Week 1 Day 3-5
- 抽 `internal/providers/dashscope/image.go`：调用 DashScope OpenAI 兼容 `/v1/images/generations`
- 抽 `internal/providers/dashscope/llm.go`：调用 DashScope OpenAI 兼容 `/v1/responses`
- 抽 `internal/providers/registry.go`：4 类 provider 注册（image/video/llm/audio）

### Week 2 Day 1-3
- 抽 `internal/assets/asset.go`：CRUD + 状态机 + 2D 矩阵查询
- 抽 `internal/workflow/stage.go`：14 Stage 编排（节点入度/出度/门禁）
- 抽 `internal/api/handler.go`：HTTP API（项目/资产/工作流/任务）

### Week 2 Day 4-5
- 端到端：qingchun_fuhou_fuhou 项目用 v5.0 重跑 Stage 0-0.6
- 验证：3 张 test shot 跑通（character C01 / scene S01 / prop P01）
- 对比 v4.0.33 效果，**目标 1 张出图成功 ≥ v4.0.33**

---

## 9. 不抄 Toonflow 的具体边界

**重写边界**（v5.0 不复制）：
- ❌ Markdown 文件结构（YAML frontmatter + 中文标题）
- ❌ "约束手册" 命名
- ❌ "R1-Rn / X1-Xn" 编号习惯
- ❌ "必守/严禁" 措辞
- ❌ 任何具体的中文 prompt 句子

**借鉴设计**（v5.0 可用，但重新表述）：
- ✅ "二维矩阵" 概念（行=基底，列=资产）
- ✅ "约束表" 结构（dimension/rule/prompt_fragment）
- ✅ "视图定义" 结构（position/angle/frame/requirement）
- ✅ "8 维空间规范" 字段（v5.0 字段名不同）
- ✅ "4 道防线" 思路（v5.0 重新命名）

**完全独立**：
- ✅ 字段命名（v5.0 用 Go struct tag，Toonflow 用 Markdown）
- ✅ 存储格式（v5.0 JSON + Go binary，Toonflow Markdown）
- ✅ 业务术语（v5.0 用自己项目术语，不沿用 Toonflow）
- ✅ Prompt 措辞（v5.0 prompt 完全自己写，**严禁复制 Toonflow prompt 字段**）
