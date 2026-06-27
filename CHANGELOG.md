# 修改日志 (CHANGELOG)

## 2026-06-27 — v4.0.32 基底注入修复（场景/道具 prompt 模板）

### 背景

v4.0.31 把基底前移到 Stage 0.0 锁定，但 Stage 3 母图生成的 3 个 prompt 模板（character/scene/prop）**没有真正消费基底**：

- 模板末尾没有 `{style_prefix}` / `{style_suffix}` / `{style_negative}` 等占位符
- compile 脚本没有调用 `load_style_baseline_kwargs()` 加载基底配置
- **scene 模板第 7 行硬编码"修仙题材"**（女频现代豪门项目不适用）
- **scene 模板第 20 行硬编码"做序号和文字简单标注"**（导致 qwen-image-max 写中文乱码/编号跳号）
- **prop 模板简陋**根因是 source.md 关键道具 P01 描述仅 3 行（归属/作用/外观），`_extract_prop_dimensions` 用 keyword 字典匹配失败全部维度为空
- 自渡指出 prompt 定位错误：**母图是垫图不是终稿**，模板偷塞"蔓延的鲜血/女秘书离去的身影/麝香气味"等剧本叙事词汇

### 主要改动

1. **`scripts/compile_common.py` 新增 `load_style_baseline_kwargs()` 函数**
   - 读取 `config/style_baselines.json`
   - 返回 6 个字符串：`style_prefix` / `scene_supplement` / `style_suffix` / `global_suffix` / `style_negative` / `global_negative_anti_conflict`
   - 支持 13 套基底（从 9 套到 13 套扩展）

2. **`prompts/character_identity_sheet.md` 第十阶段加 6 个占位符**
   - 末尾追加 `{style_prefix} {scene_supplement} {style_suffix} {global_suffix} {style_negative} {global_negative_anti_conflict}`

3. **`prompts/scene_key_visual.md` 第九段加 6 个占位符**
   - 末尾追加 6 个基底注入占位符

4. **`prompts/prop_key_visual.md` 新段加 6 个占位符**
   - 末尾追加 6 个基底注入占位符

5. **`scripts/compile_character_prompts.py` 签名加 `project_dir` 参数**
   - main 调用传入 `project` 目录
   - 调用 `load_style_baseline_kwargs()` 拿 6 个字符串
   - 传给 `fill_template` 作 kwargs

6. **`scripts/compile_scene_prompts.py` 签名加 `project_dir` 参数**
   - main 调用传入 `project` 目录
   - 调用 `load_style_baseline_kwargs()` 拿 6 个字符串
   - 传给 `fill_template` 作 kwargs

7. **`scripts/compile_prop_prompts.py` 签名加 `project_dir` 参数 + 新增 `_extract_prop_dimensions_llm()`**
   - 旧 `_extract_prop_dimensions` 用 keyword 字典匹配失败 → 改为 LLM 调用
   - 用 `qwen3.7-plus-2026-05-26`（带日期后缀）从外观描述抽 3 维度
     - 材质色泽 / 造型比例 / 视觉锚点
   - 删"环境与光影"维度（避免被模型吃进"环境氛围"变剧本味）
   - 删"造型与状态"中"状态"维度（避免"散发着刺鼻麝香气味"等使用痕迹）
   - fallback 到旧格式

8. **scene 模板第 7 行"修仙题材"→`{genre}` 变量**
   - `compile_scene_prompts.py` 读 `project_spec.json` 的 `genre.freq` 字段（"女频"）
   - 模板第 20 行"做序号和文字简单标注"→"仅用数字 1-6 做无文字编号"

9. **provider_gate.json 改 `model: qwen-image-max` + `production_allowed: true`**
   - 备份保留

### 验证

- 3 张 test shot 全跑通（C01 林晓琳 / S01 沈家别墅后院 / P01 麝香荷包）
- 全部落盘至 `assets/{type}/{id}/`，manifest 入册
- C01 7.5/10（画风统一，手指/项链微瑕）认可过关
- S01 6.0/10（氛围统一，文字乱码/编号跳号硬伤）已修复
- P01 5.0/10（识别度差，破旧粗麻布片缺锦缎绣花荷包特征）已修复
- 累计 v4.0.32 test shot 成本 ¥0.60（T1 ¥0.20 + T2+T3 ¥0.40）

### 保留事项

- v4.0.32 是过渡版，治本升级 v4.0.33+ 启动中
- 3 模板将加"垫图职责声明"段（剥离剧本味/使用痕迹/动态/表情）
- 场景模板加 8 维空间规范 + 9 条严禁 + 季节色调（参考 Toonflow art_scene.md）
- 道具模板加 6 类分类 + 4 道"严禁出现人物"防线 + 四宫格 2x2（参考 Toonflow art_prop.md）
- 引入 Toonflow 二维矩阵：art_skills（9 套美术基底）× story_skills（12 套题材）自由组合

---

## 2026-06-26 — v4.0.31 美术基底前移至 Stage 0.0 预检阶段（治本画风分裂）

### 背景

2026-06-22 yujian_yihuafei 项目跨模型/跨 prompt 画风分裂，沉没成本 ¥8.40。根因：未在**最早阶段**锁定美术基底。v4.0.22 时把基底选择放到 Stage 1 立项第 7 门禁——但 Stage 1 仍属"初评不阻塞"区（v4.0.19 原则），导致基底未锁仍可推进到 Stage 3 母图生成。v4.0.31 把基底前移至 **Stage 0.0 预检阶段**，与频段、调性同级作为**阻塞门禁第 6 项**——从最早阶段就把画风源头锁住。

### 主要改动

1. **`references/stage0-sop.md` Stage 0.0 预检节** — 12 项 → 13 项（前 10 阻塞 + 后 3 警告），第 6 项新增「基底确认」（project_spec.style_baseline 已填 13 套基底 ID 之一），新增 13 套基底清单段
2. **`scripts/check_stage0_readiness.py` 新增 `check_style_baseline_confirmed()`** — 与 check_freq_confirmed / check_tone_confirmed 同一模板，13 套合法 ID 硬编码（避免 import style_baseline 引入循环依赖），注册到 main checks 列表第 6 项
3. **`scripts/check_stage0_readiness.py` `ensure_project_skeleton()` 更新** — skeleton 默认值加 `style_baseline: None` 字段（v4.0.31 标记），comment 更新
4. **`scripts/stage0_rules.py` 注释更新** — 顶部 docstring 标 v4.0.31；Stage 1 第 4 项说明改「降级为二次自检（默认通过）」
5. **`SKILL.md`、`美术基底锁定`整段前移** — 改写为「美术基底锁定（v4.0.22 新增，v4.0.31 前移至 Stage 0.0）」
6. **`WORKFLOW.md` Stage 0.0 节同步** — 12 项 → 13 项
7. **`references/visual_style_unification_strategy.md`** — 第 4 节 Stage 1 第 7 门禁整段重写
8. **`scripts/compile_sop_html.py` 三处同步**
9. **`sop_pipeline.html` 重新生成** — 14 Stage / 43 scripts / 21 gates

### 关键决策

- **基底前移是治本** — 基底是画风源头，应与调性（情感基调）同阶段确认
- **Stage 1 不再阻塞** — 遵循 v4.0.19"初评不阻塞"原则
- **跨 Stage 切基底 = 警告** — 可 user override 但需记录理由
- **13 套 ID 硬编码两处**（`stage0_rules.STYLE_BASELINE_IDS` + `check_style_baseline_confirmed` 内部 VALID_BASELINES）— 保持与 `style_baselines.json` 单一源一致

### 验证

- 3 个 py_compile 通过
- 重新生成 `sop_pipeline.html`（14 Stage / 43 scripts / 21 gates）
- `qingchun_fuhou_fuhou` Stage 0.0 跑通：13 项 0 FAIL / 0 WARN
- `style_baseline_gate_check(project_spec)` 返回 `{'pass': True, 'baseline': 'cinematic_realistic', 'reason': None}`

---

## 2026-06-26 — v4.0.30 100+ 集位宽动态扩展（ep_pad 统一入口）

### 背景

项目初期 10-30 集，`:02d` 两位补足够用。100+ 集（长剧 / 多正剧）时第 100 集被排到第 10 集前（字典序），文件名 / 资产 ID / 报告排序乱套。本次重构加 `common.ep_pad(n, project_dir)` 统一入口，动态按当前项目集数算位宽。

### 主要改动

1. **新增 `common.ep_pad(n, project_dir=None)`** — 1-99 集项目返回两位（`01`），100+ 集项目返回三位（`001`）。不传 `project_dir` 时按 99 上限算（两位，向后兼容）
2. **5 个核心脚本改用 `ep_pad`** 替换散点 `:02d`：
   - `scripts/check_0_3_to_0_4.py` — 路径 `第{ep_pad}集.md` + 报告 `EP{ep_pad}`
   - `scripts/check_0_4_visual.py` — 路径 + 报告
   - `scripts/check_0_5_producibility.py` — 路径 + 报告
   - `scripts/compile_storyboard.py` — 资产 ID
   - `scripts/common.py`（自身）

3. **8 文件 +97/-33 行**

---

## 2026-06-25 — v4.0.29 拆分独立 skill 同步 + ensure_project_skeleton + PowerShell 必设

### 主要改动

1. **Stage 0-0.6 剧本改编拆分为独立 Skill**：`novel-to-manga-studio`（15 脚本 + 资源到位）
2. **路径解析 BOM + PowerShell 兼容**：Stage 0.0 预检 6 FAIL/3 WARN 修复
3. **`common.py` 新增 `get_episode_count()`** 动态获取集数
4. **全量扫描 + 切换 6 处遗漏硬编码** `range(1,11)` → `range(1, get_episode_count() + 1)`
5. **BOM 修复**：3 文件 BOM 修复，2 次端到端测试无障碍
6. **`check_stage0_readiness.py` 加 `ensure_project_skeleton()`**（非阻塞创建 project_spec.json 骨架）
7. **commit e71f276** "v4.0.29: 拆分独立 skill 同步 + ensure_project_skeleton + PowerShell 必设"

---

## 2026-06-25 — v4.0.28 剧本改编铁律版 SOP + 10 集门禁清零

### 主要改动

1. **Stage 0 全线通关**：EP01-10 门禁清零（0 结构 FAIL），进入 0.3a
2. **beat 标签统一**：抽取独立 JSON 配置 `config/beat_tags_enum.json`
3. **打脸循环从 `beat_tags.py` 和 `check_0_2_to_0_3.py` 移除**
4. **4 个临时脚本正式命名**：per_episode_assets.py / check_0_3_to_0_4.py / check_0_4_visual.py / check_0_5_producibility.py
5. **Stage 0 SOP 铁律版固化**：`references/stage0-sop.md`，WORKFLOW.md 已替换
6. **commit 862944c + tag v4.0.28 annotated**

---

## 2026-06-25 — v4.0.26 剧本改编修复 + 10 集全链重跑

### 主要改动

1. **从 git 恢复 `write_episode_from_design.py`** 加入 3 个治本修复
2. **EP01-10 全链重跑**：215 镜 / 23 场景
3. **beat_tags.py 新增女频体裁感知** 跳过打脸循环检测
4. **check_0_2_to_0_3.py 兼容 blockquote 格式**
5. **postfix_beat_tags.py 后处理** 补充 contrast / reversal 标签

---

## 2026-06-25 — v4.0.24 场景图提示词工程 4 件套

### 主要改动

1. **`prompts/scene_key_visual.md` 第七段** — 19 词禁人词
2. **`references/9angles_realistic.md`**（2.5KB 9 镜写实古风版）
3. **`scripts/compile_scene_prompts.py --complexity`** 三档分级
4. **multi-image ref probe**（不通）确认 i2i 走 prompt 注入角色外观

---

## 2026-06-24 — v4.0.22 美术基底锁定体系

### 主要改动

1. **`config/style_baselines.json`** 14.5KB（13 套基底）
2. **`scripts/style_baseline.py`** 7.6KB CLI 工具（4 模式）
3. **`references/visual_style_baselines.md`** 7.4KB + `visual_style_unification_strategy.md` 3.3KB
4. **`stage0_rules.py` 第 7 门禁 `style_baseline_locked`**

---

## 2026-06-22 — v4.0.20 逐镜故事板 + git push 教训

### 主要改动

1. **`scripts/compile_storyboard.py` 新增 `--mode per-shot` 和 `--mode 6panel` 兼容**
2. **git push 教训**：push 前文件列表必须确认每个存在，不能用 `<>` 占位符
3. **tag 在 commit 之后打**

---

## 历史版本（v4.0.0-v4.0.19）

- v4.0.19 Stage -1 取消 + Stage 12 数据复盘
- v4.0.18 LLM 驱动剧本生成
- v4.0.17 叙事块驱动重写
- v4.0.16 题材分类器
- v4.0.15 修真 FALLBACK 5→20 句
- v4.0.14 题材自适应词表
- v4.0.0 Stage 0 三层校验重构
- v3.2.x 集中规则改造
- v3.0 完整视频链路
- v2.1.0 视频拼接 + 质检
- v1.1.x 治理层
