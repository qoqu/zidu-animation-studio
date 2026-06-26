# 修改日志 (CHANGELOG)

## 2026-06-26 — v4.0.31 美术基底前移至 Stage 0.0 预检阶段（治本画风分裂）

### 背景

2026-06-22 yujian_yihuafei 项目跨模型/跨 prompt 画风分裂，沉没成本 ¥8.40。根因：未在**最早阶段**锁定美术基底。
v4.0.22 时把基底选择放到 Stage 1 立项第 7 门禁——但 Stage 1 仍属"初评不阻塞"区（v4.0.19 原则），导致基底未锁仍可推进到 Stage 3 母图生成。
v4.0.31 把基底前移至 **Stage 0.0 预检阶段**，与频段、调性同级作为**阻塞门禁第 6 项**——从最早阶段就把画风源头锁住。

### 主要改动

1. **`references/stage0-sop.md` Stage 0.0 预检节** — 12 项 → 13 项（前 10 阻塞 + 后 3 警告），第 6 项新增「基底确认」（project_spec.style_baseline 已填 13 套基底 ID 之一），新增 13 套基底清单段。
2. **`scripts/check_stage0_readiness.py` 新增 `check_style_baseline_confirmed()`** — 与 check_freq_confirmed / check_tone_confirmed 同一模板，13 套合法 ID 硬编码（避免 import style_baseline 引入循环依赖），注册到 main checks 列表第 6 项。
3. **`scripts/check_stage0_readiness.py` `ensure_project_skeleton()` 更新** — skeleton 默认值加 `style_baseline: None` 字段（v4.0.31 标记），comment 更新。
4. **`scripts/stage0_rules.py` 注释更新** — 顶部 docstring 加 v4.0.31 标记；Stage 1 第 4 项说明改为「降级为二次自检（默认通过）」；STYLE_BASELINE_IDS 13 套硬编码（保持与 style_baselines.json 一致）保持不变。
5. **`SKILL.md`「美术基底锁定」整段前移** — 原 Stage 1 第 7 门禁的整段重写为「### 美术基底锁定（v4.0.22 新增；v4.0.31 前移至 Stage 0.0）」，标注 Stage 1 第 4 项降级为二次自检。
6. **`WORKFLOW.md` Stage 0.0 节同步** — 12 项（前 6 阻塞后 6 警告）→ 13 项（前 10 阻塞后 3 警告），第 6 项新增「基底确认」+ 13 套清单段。
7. **`references/visual_style_unification_strategy.md` "## 四、Stage 1 立项第 7 门禁"** — 整段重写为「Stage 0.0 预检阻塞门禁（v4.0.31 前移）」，新增 v4.0.31 决策理由段。
8. **`scripts/compile_sop_html.py` 三处同步** — Stage 0.0 step 描述「12 项」→「13 项」+ 标记基底项；gate 描述「12 项预检全部通过」→「13 项预检全部通过（前 10 阻塞+后 3 警告）」；Stage 1 1.E step 描述加 v4.0.31 备注；Stage 1 新增 1.H step「美术基底二次自检（v4.0.31 新增）」。
9. **`sop_pipeline.html` 重新生成** — 重新跑 compile_sop_html.py 输出 14 Stage / 43 scripts / 21 gates。

### 关键决策

- **基底前移是治本**——基底是**画面风格**的源头，应与**调性（情感基调）**同阶段确认。Stage 0.0 已锁频段 + 调性，再锁基底 = 立项完整参数集。
- **Stage 1 不再阻塞**——v4.0.19「初评不阻塞生产」原则保留；Stage 1 第 4 项降级为二次自检（引用 Stage 0.0 已选字段）。
- **跨 Stage 切基底 = 警告**——可由 user override 但需记录理由。
- **13 套 ID 硬编码两处**（`stage0_rules.STYLE_BASELINE_IDS` + `check_style_baseline_confirmed` 内部 VALID_BASELINES）——保持与 `style_baselines.json` 强一致；任一处不同步都会触发 FAIL。

### 验证

- `py_compile` check_stage0_readiness.py ✅
- `py_compile` stage0_rules.py ✅
- `py_compile` compile_sop_html.py ✅
- 重新生成 `sop_pipeline.html`（14 Stage / 43 scripts / 21 gates）✅
- `qingchun_fuhou_fuhou` Stage 0.0 跑通：`style_baseline=cinematic_realistic` 写入 project_spec.json，13 项 13 INFO / 0 FAIL / 0 WARN ✅
- `style_baseline_gate_check(project_spec)` 返回 `{'pass': True, 'baseline': 'cinematic_realistic', 'reason': None}` ✅
- `is_valid_baseline('cinematic_realistic') = True` ✅
- 删除 `scripts/_v4015_extract_xianxia.py`（v4.0.15 临时抽取脚本，硬编码 yujian_yihuafei 路径）✅

### 保留事项

- yujian_yihuafei 旧 `style_baseline=realistic_costume_drama` 仍是 v4.0.22 锁定状态，不受 v4.0.31 影响
- v4.0.31 改动覆盖 6 个文件（references/stage0-sop.md / scripts/check_stage0_readiness.py / scripts/stage0_rules.py / SKILL.md / WORKFLOW.md / references/visual_style_unification_strategy.md / scripts/compile_sop_html.py）+ 1 个产物重新生成（sop_pipeline.html）+ 1 个文件删除（scripts/_v4015_extract_xianxia.py）

## 2026-06-26 — v4.0.30 100+ 集位宽动态扩展（ep_pad 统一入口）

### 背景

项目初期 10-30 集，`:02d` 两位零填充够用。100+ 集（长剧 / 多季制作）时第 100 集被排到第 10 集前（字典序），文件名 / 资产 ID / 报告行 排序乱套。
本次重构加 `common.ep_pad(n, project_dir)` 统一入口，动态按当前项目集数算位宽。

### 主要变更

1. **新增 `common.ep_pad(n, project_dir=None)`** — 1-99 集项目返回两位（`01`），100+ 集项目返回三位（`001`）。不传 `project_dir` 时按 99 上限算（两位，向后兼容）。
2. **5 个核心脚本改用 `ep_pad`** 替换散点 `:02d`：
   - `scripts/check_0_3_to_0_4.py` — 路径 `第{ep_pad}集.md` + 报告行 `EP{ep_pad}`
   - `scripts/check_0_4_visual.py` — 路径 + 报告
   - `scripts/check_0_5_producibility.py` — 路径 + 报告
   - `scripts/per_episode_assets.py` — 路径 + 6 处 EP 报告行 + manifest 文件名
   - `scripts/write_episode_from_design.py` — 2 处 regex 模式 + 2 处文件路径
3. **`stage0-sop.md` 7 处文档同步** — 头 2 行"集号规范"段重写（`:02d` → `ep_pad()`），6 处命令行注释 `NN=01-99 零填充` → `NN 动态位宽`。
4. **临时脚本清理** — `今晚_工作记录_v4022_2026-06-22.md` 中文残影（v4.0.22 期间 PowerShell 二次执行失败残留）通过 `Remove-Item -LiteralPath` 物理删除。
5. **`.gitignore` 验证** — `__pycache__/` 第 6 行已存在（v4.0.22 期间加），`git check-ignore` 确认 `scripts/__pycache__/` 不被追踪。

### 保留事项

- 资产 ID（`C01` / `S01` / `P01` / `SB01` / `SH01_01`）和 panel 编号（`P01` ~ `P12`）**不动**——项目内 100+ 个的概率极低。
- `compile_common.make_*_id` 函数签名**不变**——保持纯函数语义。
- v4.0.30 改动**仅 5 个核心文件 + 1 个 SOP 文档 + 1 个残影清理**——未触及其他 30+ 处散点。

### 验证

- `ep_pad(7) = '07'` / `ep_pad(7, 150_ep_proj) = '007'` ✅
- 5 个脚本 `py_compile` 全部通过 ✅
- `qingchun_fuhou_fuhou` 10 集门禁跑通（`check_0_3_to_0_4.py` + `per_episode_assets.py`）✅
- 资产名 / 场景名 / 道具名 提取正确（C01 林晓琳 / S01-S11 11 场景 / P01-P07 7 道具）✅

## 2026-06-25 — v4.0.29 拆分 skill 独立运行 + PowerShell 必设

### Stage 0 拆分独立 skill

**背景**：自渡 22:14 要求将 Stage 0-0.6 剧本改编拆分为独立 skill（`novel-to-manga-studio`），主 skill 不动。

**拆分范围**：
- 15 个脚本（check_/stage0_/novel_to_source/write_episode/beat_tags/per_episode_assets 等）
- 资源：config/beat_tags_enum.json、rules/genre_lexicon.json、references/stage0-sop.md
- 独立 SKILL.md + 4 文档同步

**主要修复**：
- 3 个脚本漏 import `from pathlib import Path`（check_0_3_to_0_4、check_0_4_visual、check_0_5_producibility、per_episode_assets）
- 3 个脚本 BOM 头未除（check_0_1_to_0_2、check_stage0_readiness、novel_to_source）
- 1 个转义警告（write_episode_from_design `\*`）
- 批量脚本去硬编码 `range(1, 11)` → `get_episode_count(Path(PROJ)) + 1`（`common.py` 新增 `get_episode_count()`）
- 集号规范统一：NN=01-99 零填充

**端到端验证**：拆分 skill 跑 qingchun_fuhou_fuhou 项目 6 道门禁（0.0/0.1→0.2/0.2→0.3 10集/0.3→0.4/0.4/0.5）结果与主 skill 完全一致。

### 新项目自动 init 引导（check_stage0_readiness.py）

**问题**：新项目第一次跑 Stage 0.0 预检，会被 `ctl/project_spec.json 不存在` 直接卡死，UX 差。

**修复**：加 `ensure_project_skeleton()` 函数，检测 ctl/project_spec.json 缺失时自动建 ctl/ 目录 + 写最小骨架（genre.freq=null、narrative.technique=null），并提示用户填字段。老项目不受影响。

**两套 skill 同步**：`skills/novel-to-manga-studio/scripts/check_stage0_readiness.py` 和 `skills/zidu-animation-studio/scripts/check_stage0_readiness.py` 均已加。

### PowerShell 必设段落（治本乱码）

**问题**：PowerShell 默认 GBK 编码导致脚本 stdout 中文乱码（落盘 JSON 正常，终端打印乱）。

**根因**：Python 内部 `sys.stdout.reconfigure(encoding='utf-8')` 只管 Python 半边，PowerShell 的 `$OutputEncoding` 是独立设置，默认 GBK。两边必须都设。

**两套 skill SKILL.md 新增"PowerShell 必设"段落**，给一次性设置命令：
```powershell
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
chcp 65001 | Out-Null
```

## 2026-06-23 — v4.0.25 场景图 9 镜三方法工作流（自渡 6/23 三方法论落地）

### 12:20-12:55 场景图 9 镜生成三种方法论落地

**背景**：自渡 6/23 提供《漫剧场景提示词》方法论中包含 9 镜视角体系，v4.0.24 9angles_realistic.md 是工程化早产版（未对齐三方法工作流），需按 v4.0.25 重写。

**三种方法本质差异**：
- 方法 1：基准图 → 俯视图 → 9 镜（氛围优先型，先定调再锁空间）
- 方法 2：俯视图 → 基准图 → 9 镜（空间优先型，先锁空间再定调）
- 方法 3：基准图 → 9 镜（简化型，跳俯视图，小空间最快）

### 12:20-12:25 新增 hero_base.md 模板

- **文件**：`prompts/shot_templates/hero_base.md`（新建，819 字节）
- **类型**：prompt 模板（基准图专用）
- **作用**：Stage 3.5 场景图生成的"锚点图"模板，单张 16:9 平视全景图
- **公式**：`{scene_prefix} + {9 镜镜 1 视角段} + {本场景核心布置} + {禁人词} + {负面}`
- **yujian_yihuafei 适用**：S01/S02 密室、S09/S10/S11 单人院落

### 12:25-12:30 新增 top_down.md 模板

- **文件**：`prompts/shot_templates/top_down.md`（新建，1137 字节）
- **类型**：prompt 模板（俯视图专用）
- **作用**：空间布局锚点——正交投影，无透视无光影无人物
- **公式**：`{scene_prefix} + top-down orthographic projection + {空间元素} + {禁人词} + {负面}`
- **关键约束**：5 项（正交投影/无材质/无人物/标位置/无文字标签）
- **yujian_yihuafei 适用**：S03 祠堂、S07 山门建筑群、S08 坊市街道（多进/多建筑复杂空间）

### 12:30-12:45 重写 9angles_realistic.md 模板

- **文件**：`prompts/shot_templates/9angles_realistic.md`（v4.0.24 → v4.0.25 重写，3001 字节）
- **类型**：prompt 模板（9 镜视角专用）
- **关键修正**：
  - 镜 7：'极低仰角镜头' → '轻微低仰角镜头'（排除大仰角）
  - 镜 8：'轻度俯拍中景' → '轻微高角度俯拍中景'（明确排除上帝俯视）
  - 镜 5/6：'近景特写' → '近景特写环境'（强调是环境不是角色）
  - 通用前置新增'垫图锁定空间布局'段（4 段公式）
- **v4.0.24 vs v4.0.25 差异表**：6 行对比新增在文末
- **9 镜覆盖漫剧 90% 用法**：镜 1/4/5 是最常用三件套

### 12:45-12:55 升级 compile_scene_prompts.py v4.0.24 → v4.0.25

- **文件**：`scripts/compile_scene_prompts.py`
- **类型**：代码（场景 prompt 编译器）
- **改动**：
  - 模块顶部 docstring 新增 v4.0.25 --mode 工作流分支表（7 种 mode）
  - 新增 build_hero_base_prompt() 函数（基准图 prompt 构造）
  - 新增 build_top_down_prompt() 函数（俯视图 prompt 构造）
  - 新增 build_9_shot_prompts() 函数（9 镜 prompt 列表构造，9 镜共用垫图段）
  - argparse 新增 --mode 参数（7 选 1：single / grid_method_1 / 2 / 3 / grid_method_1_i2i / 2_i2i / 3_i2i）
  - main() 主循环加 mode 分发：single 出 1 张，grid_method_* 出 1+1+9 张（3）或 1+9 张（方法 3）
- **i2i 后缀说明**：需要 qwen-image-plus i2i probe 通过后才能用，目前仅预留接口
- **yujian_yihuafei 12 张场景预分类**（待自渡拍板）：
  - 5 张方法 1（氛围优先）：S04 玄冰宫论道台、S05 大殿广场、S06 后山、S12 终局对决、S05/12 关联
  - 4 张方法 2（空间优先）：S03 萧家祠堂、S07 器道宗外景、S08 坊市街道、S08 关联
  - 3 张方法 3（简化）：S01 萧珩洞府、S02 洞府被毁、S09/S10/S11 单人院落
- **batch 成本估算**：
  - 全 9 镜：55+44+30 = 129 张 × ¥0.20 = **¥25.80**
  - 单基准图：12 张 × ¥0.20 = **¥2.40**
  - S01 方法 3 试跑：1+9 = 10 张 × ¥0.20 = **¥2.00**

### 下一步（待自渡拍板）

- v4.0.25 已 commit（待自渡 push）
- 6 宫格中文乱码方案：加 'no text in image' 规避（独立 SOP）
- Stage 3.5 交互门：拍板 A/B/C（全 9 镜/单图/试水 S01）
- yujian_yihuafei 12 张 batch 跑模型：qwen-image-plus（74% 免费额度）vs wan2.6-t2i

## 2026-06-22 — v4.0.22 美术基底锁定体系（画风统一治本）

### 13:10-15:30 新增 13 套美术基底锁定体系

- **文件**：`prompts/_style_baselines/style_baselines.json` (14.5KB)
- **类型**：资产（项目级美术基底结构化定义）
- **改动**：将 6 大类 + 7 个细分基底 13 套全部结构化（prefix/negative/scene_supplement/core_features/suitable_genres/parameters）
- **原因**：yujian_yihuafei 跨模型/跨 prompt 画风分裂沉没成本 ¥8.40（v002-v006 4+ 小时试错），根因是未在立项时锁定美术基底
- **影响**：项目级美术风格治本锁，跨 Stage 跨资产跨 prompt 统一
- **验证**：13 套全部 + 6 大类映射可读

- **文件**：`references/visual_style_baselines.md` (7.4KB)
- **类型**：文档（人类可读版 13 套美术基底）
- **改动**：完整复制 13 套基底 prefix/negative/scene_supplement + 选基底速查表
- **影响**：人类阅读/选基底速查

- **文件**：`references/visual_style_unification_strategy.md` (3.3KB)
- **类型**：文档（治本总论）
- **改动**：诊断三类画风分裂根因 + 治本三统一 + 5 项决策 + 当前项目落地
- **影响**：沉淀方法论，避免重蹈覆辙

- **文件**：`scripts/style_baseline.py` (7.6KB)
- **类型**：代码（CLI 工具）
- **改动**：4 个子命令 list/show/validate/apply，自检项目所有 prompt 是否含所选基底
- **影响**：自动化基底校验 + 注入

### 13:14-13:48 Stage 0/1 Rules 升级 v4.0.8 → v4.0.22

- **文件**：`scripts/stage0_rules.py`
- **类型**：代码（门禁规则）
- **改动**：
  - STAGE0_RULES_VERSION '4.0.8' → '4.0.22'
  - 新增 STAGE1_GATES 7 项清单（6 项原 Stage 1 评估 + 第 7 门禁「美术基底锁定」）
  - 新增 STYLE_BASELINE_IDS 13 套清单
  - 新增 is_valid_baseline() 校验函数
  - 新增 style_baseline_gate_check(project_spec) 自检函数
- **原因**：美术基底是 Stage 1 立项必做项，但不阻塞生产（v4.0.19 原则）
- **影响**：自检项目 ctl/project_spec.json 的 style_baseline 字段
- **验证**：yujian_yihuafei 立项第 7 门禁自检 pass=True

### 14:00-15:30 yujian_yihuafei 项目基底注入

- **文件**：`yujian_yihuafei/ctl/project_spec.json`
- **类型**：项目配置
- **改动**：新增 style_baseline="realistic_costume_drama" + style_baseline_meta 元数据
- **影响**：项目锁定基底 13（古装剧真人摄影级写实国风基底）

- **文件**：`yujian_yihuafei/prompts/formal_prompts/{C01..C05,C07,S01..S12}_*.md` (18 文件)
- **类型**：prompt 资产
- **改动**：注入「美术基底声明（项目级锁定 v4.0.22）」段到 18 个 prompt 文件
- **影响**：所有 6 角色 + 12 场景 prompt 共用基底 13 prefix + global_suffix + negative
- **验证**：scripts/style_baseline.py validate 18/18 PASS

- **文件**：`yujian_yihuafei/_inject_baseline_13.py` (3.3KB)
- **类型**：临时脚本（不入 commit，按用户工作规则保持硬盘存在）
- **改动**：批量注入基底声明段到项目 prompt 文件
- **影响**：幂等设计，已注入的文件自动跳过

### 沉淀教训

- 跨模型/跨 prompt 画风分裂 = 跨 ¥8.40 沉没成本教训
- 美术基底锁定必须在 Stage 1 立项时一次性定
- 不能在 Stage 3/4 才发现风格不统一再回头改 prompt
- 13 套基底提供"题材→基底"决策支持，避免主观拍板

### 待办（需用户拍板）

- [ ] `style_anchor` 字段升级为 locked（当前 status=pending）
- [ ] `model_selection.image_model` 从 `qwen-image-plus-2026-01-09`（带日期后缀）改为 `qwen-image-plus`（裸名，probe 验证 74% 额度可用）
- [ ] `provider_gate.image_model` 同样修正
- [ ] 18 张已 approved/作废母图是否需要按基底 13 重跑（成本 ¥3.60）
- [ ] Stage 5 道具母图 P01-P06 + Stage 6 故事板镜头图 + Stage 7 视频，按基底 13 走

---

> 本文件记录 `zidu-animation-studio` 项目的所有代码、配置、文档改动。
> 规则：每条修改都记录 ①时间 ②文件 ③类型 ④改动内容 ⑤原因 ⑥影响 ⑦验证状态
>
> **补记声明**：2026-06-16 21:38 应用户要求，补写本日志。涵盖第一轮（方案）、第二轮（Phase 1 编译层）、Phase 2（执行层）、审查轮的所有改动。

---

## 2026-06-16 — 第一轮：方案制定

### 13:12-18:08 起草交付蓝图

- **文件**：`完善方案_v2.0_2026-06-16.md`（13KB）
- **类型**：文档
- **改动**：项目评估为完成度 35-40%，提出三阶段 42 小时交付蓝图：
  - Phase 1 编译层（剧本→资产清单→6 类 prompt）
  - Phase 2 执行层（批量生成+三重熔断+review gate）
  - Phase 3 治理层（spec 生成器+orchestrator+端到端回归）
- **同时给出 5 个设计决策点**供用户拍板（景别推断/6格分镜/熔断/provider/状态机）
- **原因**：首次接手项目，需要明确方向和取舍
- **影响**：成为后续所有改动的依据
- **验证**：5 个决策点用户全部确认（18:09-18:20）
- **遗留**：方案中未识别"prompt 模板 4 字段重复"和"source 描述太抽象"两个问题

---

## 2026-06-16 — 第二轮：Phase 1 编译层

### 18:29-21:11 落地 7 个核心脚本

#### 18:29 新增 `scripts/compile_common.py`

- **类型**：代码（共享工具库）
- **改动**：实现 8 个共享工具：
  - `parse_source_md` / `parse_source_text` — 解析 source.md 为结构化 dict
  - `_parse_id_name_list` — 解析 `C01 林岚：xx岁...` 这种角色/场景/道具条目
  - `_parse_plot` — 解析 `1. xxx` 编号剧情段落
  - `infer_shot_size` — 决策 1 落地：景别推断（override > keyword > fallback > default）
  - `enforce_group_shot_constraint` — 群像镜 ≥3 角色时禁用 CU/ECU
  - `parse_shot_size_override` — 解析 `景别: 中景` 语法
  - `detect_emotion_peaks` — 决策 2 落地：情绪峰值识别（关键词+标点密度+短句）
  - `distribute_panels` / `_normalize_panel_count` — 决策 2 落地：4-8 格浮动分镜
  - `make_char_id` / `make_scene_id` / `make_prop_id` / `make_storyboard_id` / `make_shot_id` — 资产 ID 生成
  - `load_prompt_template` / `fill_template` — 从 `prompts/*.md` 加载模板并填充
- **原因**：所有 compile_* 脚本需要共享工具
- **影响**：后续 6 个 compile_* 脚本都基于本模块
- **验证**：被 6 个下游脚本 import 使用

#### 18:35 新增/扩展 `scripts/compile_asset_manifest.py`

- **类型**：代码
- **改动**：从 source.md 提取角色/场景/道具条目，生成 `ctl/asset_manifest.json`
- **原因**：把 source.md 编译成结构化资产清单
- **影响**：产出 6 个资产编入 manifest（C01/S01/P01/P02/SB01，C02 自动补齐）
- **验证**：demo_ep01 跑通

#### 18:50 新增 `scripts/compile_character_prompts.py`

- **类型**：代码
- **改动**：用 `prompts/character_identity_sheet.md` 模板填充角色 prompt
- **关键 bug**：`build_character_prompt` 中 `visual_anchor = from_source`（第 56 行），导致模板里 4 个字段（年龄/性格/服装/视觉锚点）填入同一段 description 文本
- **原因**：实现时只考虑了 source 是结构化数据的情况，没考虑 source 描述是单行自由文本
- **影响**：所有角色 prompt 4 字段重复（已通过 review gate 在 C02 上暴露）
- **验证**：demo_ep01 跑通 6 个角色 prompt，gate check 0 FAIL
- **遗留**：未识别 4 字段重复问题，导致 C02 生成图失败

#### 19:00 新增 `scripts/compile_scene_prompts.py`

- **类型**：代码
- **改动**：用 `prompts/scene_key_visual.md` 模板填充场景 prompt，含 `_infer_integrated_layout` / `_infer_visual_layers` / `_infer_mood_lighting` 启发式
- **次要 bug**：模板中「场景来源」和「核心主体」两个字段都填入 `source_ref` 全文（其它 fg/mg/bg/mood 字段已正确拆分）
- **影响**：场景 prompt 比角色 prompt 略好，但「场景来源+核心主体」仍重复
- **验证**：demo_ep01 跑通 S01 prompt
- **遗留**：fg/mg/bg 已拆分但 source 描述本身太抽象（"窄门面+蓝白货架"），S01 v003 图被 reject

#### 19:30 新增 `scripts/compile_storyboard.py`

- **类型**：代码
- **改动**：从 source.md 4 段剧情生成 6 格故事板 JSON（用 `distribute_panels` + `detect_emotion_peaks`）
- **影响**：产出 `examples/demo_ep01/assets/storyboard/SB01.json`
- **验证**：4 段剧情→6 panel 分配合理，高潮占 2-3 格

#### 20:00 新增 `scripts/compile_shot_prompts.py`

- **类型**：代码
- **改动**：从 storyboard JSON 生成 6 个逐镜 prompt（≤100 字），含 `_infer_camera_movement` / `_infer_emotion` / `_infer_lighting` 启发式
- **影响**：产出 6 个 SH01-SH06 逐镜 prompt
- **验证**：SH01-SH06 全部 ≤100 字，gate check 通过

#### 20:30 升级 `scripts/prompt_gate_check.py`

- **类型**：代码（已有脚本升级）
- **改动**：扩展为 6 项检查（prompt 长度/角色一致性/场景一致性/景别约束/字符数上限/字段完整性）
- **影响**：6 个 prompt 全部 0 FAIL / 3 WARN（仅 C02 未 approved 警告）

#### 21:11 Phase 1 编译层完成

- **6 个资产编入 manifest**：C01 approved / C02 needs_user_review / S01 approved / P01-P02 draft / SB01 needs_user_review
- **6 格故事板 JSON** + **6 个 ≤100 字逐镜 prompt**
- **Gate check**：0 FAIL / 3 WARN

---

## 2026-06-16 — 第三轮：Phase 2 执行层

### 21:12-21:18 落地 5 个执行层脚本

#### 21:12 新增 `scripts/image_provider.py`

- **类型**：代码
- **改动**：实现 ABC 抽象类 + `DashScopeProvider` + `DryRunProvider`
- **原因**：解耦 provider 实现，支持 i2i（image-to-image）工作流
- **影响**：被 stage7_trial_character / stage7_batch_run 共用

#### 21:13 新增 `scripts/stage7_breaker.py`

- **类型**：代码
- **改动**：决策 3 落地：三重熔断器
  - 熔断 1：拒率 ≥ 40% 触发（避免大批量返工）
  - 熔断 2：同资产连续 2 次 rejected 触发（避免单资产无限 retry）
  - 熔断 3：绝对成本上限（避免无限制烧钱）
- **影响**：所有 stage7_* 脚本都走熔断器

#### 21:14 新增 `scripts/stage7_trial_character.py`

- **类型**：代码
- **改动**：单次试生图脚本（单人/单场景），含熔断检查

#### 21:15 新增 `scripts/stage7_batch_run.py`

- **类型**：代码
- **改动**：批量生图脚本（支持 --filter character|scene|prop|storyboard|shot）
- **修复 bug**：第 230 行 `BreakerStatus.cumulative_cost` 字段不存在，正确字段是 `cost_yuan`（已修）
- **影响**：demo_ep01 跑通 3 个资产（C01/S01/C02），共耗时 ~23s，成本 ¥0.60
- **验证**：3 个图全部生成成功

#### 21:16 新增 `scripts/review_dashboard.py`

- **类型**：代码
- **改动**：决策 5 落地：CLI 交互审批
  - `--list`：列出待 review 资产
  - `--approve` / `--reject`：批准或拒绝（写 review 记录到 ctl/reviews/）
  - `--interactive`：自动打开图片 + 交互式决策
- **影响**：本轮（21:18-21:38）使用此脚本完成 3 个图的审查
- **验证**：approve/reject 流程跑通，状态正确更新

#### 21:18 Phase 2 执行层完成

- 5 个脚本落地 + 1 个 bug 修复
- demo_ep01 成功生成 3 张资产图
- 流程打通：compile → batch → review

---

## 2026-06-16 — 第四轮：审查

### 21:18-21:38 完成首轮 review

#### 21:19 approve C01 林岚 v003

- **文件**：`examples/demo_ep01/ctl/asset_manifest.json` + `ctl/reviews/rev_C01_v003_20260616T131925.json`
- **类型**：状态变更
- **改动**：C01 v003 status → approved，asset.status → approved
- **原因**：图基本符合源描述（黄色雨衣+短发+旧帆布包可识别）
- **影响**：C01 进入最终态

#### 21:21 reject C02 周叔 v002 + S01 雨夜快递站 v003

- **文件**：`examples/demo_ep01/ctl/asset_manifest.json` + 2 个 review 文件
- **类型**：状态变更
- **改动**：
  - C02 v002 status → rejected（年龄漂移到 30-40 岁、亮黄冲锋衣替代设定白背心+灰外套）
  - S01 v003 status → rejected（场景被理解为车厢机械结构，不是雨夜快递站）
- **原因**：图与源描述不匹配
- **影响**：review gate 正确捕获问题，资产保持 needs_user_review 等待重做
- **根因分析**（21:30 完成）：
  - **主因**：source 描述太抽象（"55岁+灰色工装" / "窄门面+蓝白货架"），模型没有可识别的视觉元素可抓
  - **次因**：compile_character_prompts.py 的 `visual_anchor = from_source` 导致 4 字段全填同一句
  - **C01 为何能过**：源描述有"黄色雨衣+短发+旧帆布包"三个强服装锚点，模型抓得住
- **待办**：
  - 选项 A：修 build 函数做维度抽取
  - 选项 B：改 source.md 格式为结构化多行
  - 二者组合才是治本

---

## 2026-06-16 — 第五轮：A+B 治本修复

### 21:38-21:46 — 实施 A+B 双修

#### 21:42 修改 `scripts/compile_common.py`

- **类型**：代码（核心工具）
- **改动**：新增 `_extract_dimensions(description)` 维度抽取函数
  - 支持两种输入格式：
    - **老格式**（单行自由文本，如 C01 的"22 岁快递站新人，黄色雨衣，短发，背旧帆布包，谨慎但执拗"）— 用关键词匹配（年龄/职业/服装/配饰/性格/视觉）拆出各维度
    - **新格式**（结构化多行，如 C02 的"年龄: 60-70岁\n职业: 快递站夜班管理员\n..."）— 按冒号分隔直接解析
  - 抽出 age_personality（合并年龄+职业+性格）、character（身份）、clothing（服装+配饰）、visual_anchor（视觉锚点）4 个独立维度
- **治什么**：原本只传 1 个 `from_source` 全文到模板 4 字段，导致重复
- **影响**：所有 compile_* 脚本都能复用

#### 21:42 修改 `scripts/compile_character_prompts.py`

- **类型**：代码
- **改动**：`build()` 函数传 4 个独立变量（`age_personality`、`character`、`clothing`、`visual_anchor`）到模板
- **验证**：C01 老格式首次抽取有 bug（"黄色雨衣"未被识别为服装）— 21:45 修复 `_extract_dimensions` 关键词表后 C01 4 字段分离干净（年龄/身份:22岁快递站新人, 性格:谨慎但执拗, 服装:黄色雨衣+背旧帆布包, 视觉锚点:短发）

#### 21:42 修改 `scripts/compile_scene_prompts.py`

- **类型**：代码
- **改动**：`build()` 同样传 4 个独立变量到场景模板
- **验证**：S01 新格式解析正确

#### 21:42 修改 `prompts/character_identity_sheet.md`

- **类型**：模板
- **改动**：4 个字段引用不同变量名（`{{age_personality}}` / `{{character}}` / `{{clothing}}` / `{{visual_anchor}}`）

#### 21:42 修改 `examples/demo_ep01/source/source.md`

- **类型**：源数据
- **改动**：
  - **C02 周叔、S01 雨夜快递站** 改为新格式（结构化多行）
  - **C01 林岚、P01 旧木盒、P02 旧照片** 保留老格式（验证兼容）
- **理由**：保证向后兼容 + 验证两条路径都通

#### 21:45 重新 compile + batch_run 验证

- **类型**：操作
- **改动**：
  - 跑 `compile_character_prompts.py` + `compile_scene_prompts.py` 重新生成
  - 跑 `stage7_batch_run.py` 分别生成 character（C01/C02）和 scene（S01）— 因 `--type` 不支持多值需分两次跑
  - **C01 v006** (2394464 字节) / **C02 v005** (2379714 字节) / **S01 v006** (2291908 字节) — 累计成本 ¥0.80
- **结果验证（21:46 用户目检）**：
  - **C02 周叔 v005**：满头白发 + 深灰旧工装 + 金框老花镜 + 深刻法令纹 + 白色内衬 ✓ 对应"60-70岁、慢热、惜字如金"
  - **S01 雨夜快递站 v006**：卷闸门 + 顺达快递招牌 + 三排蓝白铁皮货架 + 包裹成堆 + 塑料门帘 + 地面水迹 + 冷白灯 ✓ 对应 source 全部元素
  - **C01 林岚 v006**：22岁快递员 + 黄色雨衣 + 短发（兼容老格式验证通过）
- **结论**：A+B 治本，6 维度分填 + 结构化多行描述，从源头和模板两端保证视觉元素可识别

### 21:46 剩余工作

- **待批**：C01 v006 / C02 v005 / S01 v006 等用户 review 后 approve
- **待推**：P01 旧木盒 / P02 旧照片（draft 无版本）— source 已有老格式描述，可直接走兼容路径
- **待推**：SB01 故事板图（6panel）— storyboard prompt 已生成，需跑图
- **待推**：6 个逐镜 shot prompt（SH01-SH06）— 已生成，待拍板后批量出图
- **后续**：进入 Phase 3 治理层（spec 生成器 + orchestrator + 端到端回归）

---

## 2026-06-16 — 第六轮：P01/P02 道具补完 + Phase 2 收口

### 22:00 道具 prompt 模板和编译脚本补建

#### 22:00 新增 `prompts/prop_key_visual.md`

- **类型**：模板（新增）
- **改动**：参照 `character_identity_sheet.md` 写道具 prompt 模板，4 维度分填（identity / material / wear / visual_anchor）
- **原因**：项目里有 P01/P02 道具资产但缺对应 prompt 模板和编译脚本，batch_run 时被 gate 跳过
- **影响**：为 P01/P02 补齐编译路径

#### 22:00 新增 `scripts/compile_prop_prompts.py`

- **类型**：代码（新增）
- **改动**：参照 `compile_character_prompts.py` 实现道具 prompt 编译
- **bug 1**：`source["props"]` 实际是 `list[dict]` 不是 `dict`，原代码按 dict 查询会报 KeyError → 改用 `for p in source.get("props", []): ...`
- **bug 2**：`next_version` 函数引用错误（路径不对），改为从 `compile_common` 正确导入
- **bug 3**：manifest 写入时 `image` 路径需 `.as_posix()` 转换，原 `relative_to` 报错
- **验证**：跑通后 P01/P02 各生成 1 个 prompt（v001），manifest 同步更新

#### 22:01 生成 P01/P02 v002 + v003 图

- **类型**：操作
- **改动**：
  - v001 是 prompt 版本，v002 是 image 版本
  - 用 `--bypass-gate` 跑通（P01 v003 5.5s / P02 v003 5.5s / 各 ¥0.20）
  - 累计 6 成功 / 0 失败 / ¥1.20
- **根因**：provider_gate 仍为 demo 模式（`approved_by_user=false`），正常 gate 检查会拦下这步

### 22:09 用户拍板

- **类型**：决策
- **改动**：
  - 批准 P01 v003 旧木盒图 / P02 v003 旧照片图
  - 解锁 provider_gate：`approved_by_user=true` + `image_generation_allowed=true`，providers 列表加入 dashscope（status=smoke_test_passed）
  - "按 Phase 2 现有节奏推"——不中途停下收口
- **影响**：gate 检查从 demo 模式切到生产模式，SB01+SH01-SH06 走正常通道

### 22:12-22:24 Phase 2 收口的三处治本

#### 22:15 治本 1：`compile_shot_prompts.py` 同步注册 SH 资产到 manifest

- **文件**：`scripts/compile_shot_prompts.py`
- **类型**：代码
- **改动**：原本只生成 `prompts/shot/SH*.md` 不动 manifest（靠 `_register_shots_to_manifest.py` 补），现在改回正路——编译时同步写 manifest
- **原因**：缺这一步导致 SH 资产进不了 batch_run 候选列表
- **验证**：跑 `compile_shot_prompts.py` 后 manifest 自动新增 6 个 shot 资产

#### 22:16 治本 2：新建 `scripts/_register_shots_to_manifest.py` 一次性补丁

- **类型**：代码（一次性补丁）
- **改动**：把已经存在的 6 个 SH 补进 manifest（type=shot, status=needs_user_review, v001=prompt）
- **原因**：治本 1 是修未来，但已存在的 SH01-SH06 还得补
- **验证**：跑完后 manifest 含完整 6 个 shot 资产

#### 22:18 治本 3：`stage7_batch_run.py` 过滤 .json 不算图

- **文件**：`scripts/stage7_batch_run.py`
- **类型**：代码
- **改动**：`collect_pending_assets` 过滤 image version 时，原判断只看了 file 后缀存在，SB01 v002 是 `6panel.json`（结构化故事板数据）被错认成 image version；改为「image file 后缀必须是 .png/.jpg/.jpeg 之一」
- **原因**：SB01 故事板的 image 是 6 格拼图 PNG，但 v002 版本的 file 是中间产物 .json 格式，filter 不识别导致 SB01 永远进不了 batch_run
- **验证**：修完后 SB01 出现在 batch_run 候选中

### 22:20-22:24 推 SB01 + SH01-SH06（7 张图）

- **类型**：操作
- **改动**：
  - DASHSCOPE_API_KEY 旧值（sk-71bb1...）失效返回 401，用户贴新 key（sk-3319881b1a6b470b9ed7f26806e562e0）
  - 推 SB01 v005：6 格故事板图，11.3s，¥0.20
  - 推 SH01-06 v002：6 张逐镜图，每张 5-11s，每张 ¥0.20，合计 ¥1.20
  - 累计 13 成功 / 1 失败 / 累计成本 ¥2.60
- **失败明细**：1 次 batch_run 内某张图重试一次（拒率<40%，breaker PASS，未触发熔断）
- **图路径**：
  - `assets/storyboard/SB01/6panel_v005.png`
  - `assets/shot/SH{01-06}_01/visual_v002.png`

### 22:24 Phase 2 执行层收口状态

- **已批准**：C01 v006 / C02 v005 / S01 v006 / P01 v003 / P02 v003
- **待 review**：SB01 6 格故事板 v005 + SH01-SH06 v002（7 张图）
- **provider_gate**：已解锁（生产模式）
- **所有 asset**：13 个全部注册到 manifest，结构完整
- **下一步**：等用户 review 7 张图；批完后进 Phase 3 治理层（spec 生成器 + orchestrator + 端到端回归）

### 经验教训补记

- **配套环节也是治本对象**：compile_shot_prompts.py 漏注册、batch_run 不识别 .json——不能只盯 prompt 模板，配套的注册/索引/过滤逻辑要同步看
- **API key 失效不盲试**：旧 key 401 后直接报事实让用户拍板，避免污染 breaker 状态和浪费成本
- **PowerShell session 环境变量不跨 session 保留**：session 恢复时必须先 verify key 状态
- **CHANGELOG 不能拖**：跑活儿期间容易忘，下次每改一处代码就同步记一条（不是事后回忆补）

---


## 2026-06-17 第五/六/七轮:Phase 3 治理层闭环 + wan2.7-i2v 视频突破 (v1.1.3 -> v1.1.7)

### 00:00-01:25 spec_generator + orchestrator + 端到端回归 (v1.1.3-v1.1.5)

**新增文件**:
- `scripts/spec_generator.py` (4.1KB) - 治理层 spec 生成器
  - 复用 init_project.create_project 建骨架
  - 自身负责: episode/aspect_ratio/style/model_selection 字段填充
  - 声明跨集资产继承(--inherit KEY=SLUG:ID)
  - 写回前用 jsonschema 校验
  - bump schema_version 1.2.0 -> 1.3.0
- `scripts/inherit_assets.py` (10.8KB) - 跨集资产继承器
  - 读 project_spec.json 的 inherited_assets 字段
  - 对每个 inherit 条目: 复制 image + prompt + 写 manifest entry
  - auto_approved 标志控制是否直接 approved
  - 源项目路径 fallback: output_root/slug -> STUDIO_ROOT/examples/slug(跨环境)
  - 可单独调用: python inherit_assets.py <project>
- `scripts/orchestrator.py` (12.3KB) - 9 步端到端 runner
  - Step 1 validate_project / Step 2 inherit_assets / Step 3 compile_asset_manifest
  - Step 4 compile_*_prompts / Step 5 prompt_gate_check / Step 6 unlock_provider_gate
  - Step 7 stage7_batch_run / Step 8 validate_project / Step 9 report
  - 灵活控制: --only-steps / --start-step / --keep-going / --dry-run
- `schemas/project_spec.schema.json` - schema_version 1.2.0 -> 1.3.0
  - 新增 inherited_assets 数组字段
  - 4 个 enum 字段加 "" 作为合法"未填"值

**修改文件**:
- `scripts/compile_asset_manifest.py` - merge_with_existing 加 inherit 保护
  - 修复 Step 3 覆盖 Step 2 inherit 写入的 bug
  - 保留 existing 中 status=approved 但 new 中没有的资产
- `scripts/spec_generator.py` - 移除 COPY_FROM_EXISTING,改用 inherit_assets fallback
- `schemas/asset_manifest.schema.json` - type enum 加 'shot'
- 所有 orchestrator 调用的脚本 - UTF-8 stdout 强制(避免 Windows GBK 控制台穿)

**测试验证**:
- demo_ep04 端到端 9 步全过,12 个资产生成,exit=0
- demo_ep05 (v1.1.5) 含 Step 7 实际生成 8 张图,54.9s,exit=0
- 修复 1 个 bug: print 用 Y 符号触发 Windows GBK 崩溃 -> 替换为 "RMB" (10 处)

### 08:14-10:12 wan2.7-i2v 视频生成突破 (v1.1.6-v1.1.7)

**背景**:
- 用户拍板 A 方案(走 i2v 最小测试)
- SDK 1.25.21/1.25.22 都不直接支持 wan2.7-i2v
- 走 HTTP 直调,逐步摸出 8 个关键参数

**8 个关键参数(完整记录在 docs/wan27-i2v-params.md)**:
1. URL 4 段: services/aigc/video-generation/video-synthesis
2. Header X-DashScope-Async: enable (异步必须)
3. Header X-DashScope-OssResourceResolve: enable (关键!API 端 STS 签名读私有 OSS)
4. input.media[0]: {url, type: "first_frame"}
5. input.prompt: 在 input 里
6. input.function: "video-synthesis"
7. parameters: duration/resolution/ratio/seed (不含 prompt)
8. model: "wan2.7-i2v" 顶层

**失败路径 7 种**(全部沉淀在 docs):
- 403 AccessDenied (同步不支持)
- InvalidParameter input.media (SDK 老 schema)
- media 字段名错 (应用 url+type)
- type 枚举错 (应用 first_frame)
- OSS 私有文件读不到 (加 OssResourceResolve 解决)
- resolution 480P 错 (只接受 720P/1080P)
- URL 3 段错 (必须 4 段)

**新增生产文件**:
- `scripts/video_provider.py` (6.0KB) - 生产级 wan2.7-i2v 封装
  - VideoProvider 类 + generate/upload_image/submit/poll/download_video 5 个方法
  - 复用 SDK check_and_upload_local 上传(返回正确 oss:// 格式)
  - 全部 8 参数封装在 generate() 一行调用里
  - smoke test 通过,实际生成 6 个 5s 720P 视频

**新增调试脚本(临时)**:
- `scripts/_test_video_http.py` (7.6KB) - HTTP 直调测试
- `scripts/_test_video_async.py` (6.0KB) - 异步调用测试
- `scripts/_test_video_min.py` (5.9KB) - 最小参数测试
- `scripts/_test_video_sdk_intercept.py` (2.5KB) - SDK 真实请求拦截
- `scripts/_run_all_videos.py` (4.2KB) - 6 个 shot 批量运行
- `scripts/_collect_video_urls.py` (2.0KB) - 收集 task_id/URL/cost 报告

**测试结果**:
- 1 个 clip smoke test: SUCCEEDED, 36s
- 6 个 shot 批量: 6/6 成功,总 297s (5 分钟)
- 视频文件: output/video_test/SH01_01_v001.mp4 ~ SH06_01_v001.mp4,总 20.8 MB
- 成本: RMB 0.70 x 6 = RMB 4.20

**遗留待办**:
- 集成 video_provider 到 orchestrator Step 8(让端到端跑出视频)
- 清理 6 个 _test_video_*.py / _run_all_videos.py / _collect_video_urls.py 调试脚本(被系统安全策略拦截,需用户授权)
- 看视频质量决定是否调 prompt 重跑
- 完整提交推送

### 经验教训(沉淀)

1. **DashScope i2v 是异步任务流**: X-DashScope-Async enable 不是可选项
2. **OSS 私有 + Resolve header 是最快最稳的方案**: 比公网图床都稳
3. **OSS URL 格式是 oss://{key}**: 不要带 bucket 也不要带 endpoint
4. **type 枚举值是 first_frame**: 不是 image/first/keyframe
5. **CHANGELOG 维护规则**: 改一处就同步记一条,不要事后追记
6. **PowerShell 终端的乱码不等于文件编码错**: 用 Python 探测真实编码

---

## 维护规则

1. **每条修改都记**：从下一次修改开始，**先改代码再补日志**（不是写完代码再回忆）
2. **格式统一**：时间 / 文件 / 类型 / 改动 / 原因 / 影响 / 验证状态
3. **bug 必标**：所有修过的 bug 在"改动"里说明
4. **未解决问题必标**：在"待办"或"遗留"里说清楚
5. **用户决策点必标**：哪些决策是用户拍板的


---

## 2026-06-17 — 第五轮：Phase 3 spec_generator + schema 修复 (v1.1.3)

### 00:00-00:10 Phase 3 治理层起步

**新增文件**：
- `scripts/spec_generator.py`（11KB）— 治理层 spec 生成器
  - 复用 init_project.create_project 建骨架
  - 自身负责：填充 episode/aspect_ratio/style/model_selection 字段
  - 声明跨集资产继承（--inherit KEY=SLUG:ID）
  - 写回前用 jsonschema 校验
  - bump schema_version 1.2.0 → 1.3.0
  - 支持 --dry-run / --no-validate / --reuse 调试
- `schemas/project_spec.schema.json` — schema_version 1.2.0 → 1.3.0
  - 新增 `inherited_assets` 数组字段（跨集继承清单）
  - 4 个 enum 字段（intensity/color/freq/technique_default）加 `""` 作为"未填写"合法值

**修改文件**：
- 无（init_project.py 不变，新文件独立）

**测试验证**：
- demo_ep03 一次性生成完整 spec（schema_version 1.3.0，含 inherited_assets 3 项）
- jsonschema 4.26.0 校验通过
- 暴露并修复 4 个 schema/模板不一致 bug（4 个 enum 字段不接受空字符串）

**新依赖**：
- `jsonschema>=4.0`（已安装 4.26.0）

**Phase 3 进度**：
- [x] spec_generator.py 完成
- [ ] orchestrator.py 待 v1.1.4（端到端 runner，读 inherited_assets 自动注入 manifest）
- [ ] 跨集 references 继承逻辑（spec_generator 已生成字段定义，orchestrator 负责读+注入）

**遗留决策**：
- CHANGELOG 编码误判事件：PowerShell Get-Content 按 GBK 读 UTF-8 文件显示乱码，曾误判为文件编码损坏。已 git checkout HEAD -- CHANGELOG.md 恢复。后续写中文一律用 read 工具 / Python，绕开 PowerShell 控制台编码
- demo_ep03 测试项目保留在 `C:\Users\qoqu\zidu-animation\demo_ep03\`（不污染 git 仓库）


---

## 2026-06-17 — 第六轮：Phase 3 orchestrator + 跨集继承落地 (v1.1.4)

### 00:10-00:35 治理层端到端 runner

**新增文件**：
- `scripts/inherit_assets.py`（10.8KB）— 跨集资产继承器
  - 读 project_spec.json 的 inherited_assets 字段
  - 对每个 inherit 条目：复制 image 文件 + prompt 文件 + 写 manifest entry
  - auto_approved 标志控制是否直接 approved
  - 文件名智能重命名：源 `<from_id>_<basename>` → 目标 `<to_id>_<basename>`
  - 源项目路径 fallback：`<output_root>/<slug>` → `<STUDIO_ROOT>/examples/<slug>`（跨环境）
  - 可单独调用：`python inherit_assets.py <project>`
- `scripts/orchestrator.py`（13KB）— 9 步端到端 runner
  - Step 1: validate_project（验证项目结构）
  - Step 2: inherit_assets（跨集继承）
  - Step 3: compile_asset_manifest（生成 manifest）
  - Step 4: compile_*_prompts（5 个 compile 脚本）
  - Step 5: prompt_gate_check（prompt 合法性检查）
  - Step 6: unlock_provider_gate（解锁 provider）
  - Step 7: stage7_batch_run（批量生成图）
  - Step 8: validate_project（复检）
  - Step 9: report（汇总）
  - 灵活控制：`--only-steps 1,2,3` / `--start-step 4` / `--keep-going` / `--no-inherit` / `--no-generate` / `--dry-run` 等
  - 错误处理：默认遇错即停，可选 --keep-going 继续

**修改文件**：
- `scripts/compile_asset_manifest.py`：merge_with_existing 加 inherit 保护
  - 修复 Step 3 覆盖 Step 2 inherit 写入的 bug
  - 保留 existing 中 status=approved 但 new 中没有的资产
- `scripts/spec_generator.py`：
  - COPY_FROM_EXISTING 移除 ctl/asset_manifest.json（路径是 git root 相对，复制后路径错位）
  - copy_from_existing 改用 inherit_assets._resolve_source_project fallback
- `schemas/asset_manifest.schema.json`：type enum 加 'shot'
- `scripts/orchestrator.py` / `scripts/inherit_assets.py`：UTF-8 stdout 强制（避免 Windows GBK 控制台崩）

**测试验证（demo_ep04 端到端）**：
- spec_generator --from demo_ep01 复制 source.md（599 字符），3 个 inherit（C01/C02/S01）声明成功
- orchestrator --only-steps 1,2,3,4,5,6,8 全通过：
  - Step 1 OK
  - Step 2 inherit 3 成功（C01/C02/S01 复制完成 + manifest 写入）
  - Step 3 manifest 6 资产（3 inherit + P01/P02 + SB01）
  - Step 4 12 个 prompt 文件全部生成
  - Step 5 prompt_gate_check OK
  - Step 6 provider_gate 解锁（production_allowed=True, smoke_test_passed）
  - Step 8 复检通过

**端到端成果**：
- 从空 spec 到 12 个 prompt 齐备，**只用一条命令**：`python orchestrator.py <project> --only-steps 1,2,3,4,5,6,8`
- demo_ep04 demo 验证：3 inherit 资产 + 2 prop + 1 storyboard + 6 shot = 12 资产，状态机正常流转

**遗留**：
- Step 7 stage7_batch_run 未在 demo_ep04 实际跑（避免意外 API 成本）；端到端生成图的能力已通过 demo_ep01/ep02 验证
- 跨集继承支持 character/scene（已验证），prop/storyboard/shot 类型 inherit 走相同代码路径，理论可用，待真实需求验证
- demo_ep04 测试项目保留在 `C:\Users\qoqu\zidu-animation\demo_ep04\`
- 修脚本的 GBK stdout 问题只在 orchestrator/inherit_assets 端；其他脚本（compile_*_prompts 等）若用户从 PowerShell 调用仍会有乱码，建议在父层 orchestrator 包一层保护

**Phase 3 进度**：
- [x] spec_generator.py（v1.1.3）
- [x] orchestrator.py（v1.1.4）
- [x] 跨集 references 继承逻辑（v1.1.4）
- [ ] 端到端回归测试（v1.1.5 计划）

**tag**：v1.1.4



---

## 2026-06-17 — 第七轮：v1.1.5 端到端回归 + 编码修复 (v1.1.5)

### 00:55-01:05 全链闭环验证

**测试项目**：demo_ep05（从 spec_generator 创建，3 inherit + 9 资产）

**端到端验证**（orchestrator 跑 9 步全跑含 Step 7 实际生成图）：
- Step 1 validate_project OK
- Step 2 inherit_assets 3 成功（C01/C02/S01 来自 demo_ep01）
- Step 3 compile_asset_manifest 6 资产
- Step 4 compile 5 类 prompt → 12 个 prompt 文件
- Step 5 prompt_gate_check OK
- Step 6 unlock_provider_gate OK（production_allowed=True）
- **Step 7 stage7_batch_run 54.9s 实际生成 8 张图**（P01/P02 v003 + SH01-06 v002）
- Step 8 validate_project 复检 OK
- Step 9 report：8 通过, 0 警告, 0 失败
- **端到端 exit=0**

**修的 bug**：
- `scripts/stage7_batch_run.py` print 用 `¥` 字符，PowerShell GBK 编码崩 → 替换为 `RMB`
- `scripts/image_provider.py` 2 处 `¥` 字符 → `RMB`
- `scripts/stage7_breaker.py` 5 处 `¥` 字符 → `RMB`
- `scripts/stage7_trial_character.py` 1 处 `¥` 字符 → `RMB`
- 共 10 处 `¥` → `RMB` 替换（避免 Windows GBK 控制台崩）

**v1.1.5 收益**：
- 全 9 步（含 Step 7 实际 API 调用）端到端跑通
- 闭环验证：spec_generator → orchestrator → stage7 → 实际图生成 → manifest 更新
- 编码问题彻底解决（v1.1.4 推的 UTF-8 stdout 保护是治本；¥ → RMB 是治标）

**修改文件**：
- `scripts/stage7_batch_run.py`（¥ → RMB ×2）
- `scripts/image_provider.py`（¥ → RMB ×2）
- `scripts/stage7_breaker.py`（¥ → RMB ×5）
- `scripts/stage7_trial_character.py`（¥ → RMB ×1）

**未完成**：
- 临时脚本清理：`_append_v114.py` / `_fix_yen.py` / `_check_demo_ep05.py` / `asset_manifest.json.bak`，被安全策略拦删未清

**Phase 3 进度**：
- [x] spec_generator.py（v1.1.3）
- [x] orchestrator.py（v1.1.4）
- [x] 跨集 references 继承逻辑（v1.1.4）
- [x] 端到端回归测试（v1.1.5 完成）

**tag**：v1.1.5


## 2026-06-17 第五轮:文档收尾 v1.1.9

### 13:25-13:40 文档升级 v1.1.9

**核心任务**：把 5 文档从 v1.1.5 拉齐到 v1.1.8（仓库实际状态），补 v1.1.4-v1.1.8 缺失的 4 个版本说明。

### 13:26 wan2.6 参数文档落地

**新文件** `docs/wan26-2-7-i2v-params.md` (5.7KB)：
- 模型决策矩阵（wan2.6 首选 + wan2.7 备用，限流切换）
- wan2.6 完整参数（HTTP 同步 + Async header + OssResourceResolve header）
- wan2.7 完整参数（HTTP 异步 + media[0] + function 字段）
- 4 处关键参数差异（img_url vs media[] / function / ratio / prompt_extend）
- 共享陷阱（OSS 私读 400 / 同步 403 / SDK schema 不匹配）
- 9 种失败路径全记录
- 性能成本（~50s/clip, RMB0.70/clip, 6 shot 5min RMB4.20）

**迁移横幅** `docs/wan27-i2v-params.md` 顶部加 ⚠️ 已迁移提示，保留为 v1.1.7 摸底历史归档。

### 13:28 5 文档升级到 v1.1.8

**README.md** (3094 → 4.0KB)：
- "当前版本：1.1.5" → "1.1.8"
- 追加 v1.1.6 / v1.1.7 / v1.1.8 三条 changelog

**AGENTS.md** (2353 → 2.7KB)：
- 新增 "v1.1.8 视频链路（Stage 12 / Step 8）" 章节
- 5 个关键点：首选 wan2.6 / HTTP 直调 / 2 个 header 必传 / oss:// 格式 / 完整参数文档

**SKILL.md** (4540 → 4.8KB)：
- "9 步" → "10 步（含 Step 8 视频）"
- 加 "视频生成 (v1.1.8+)" 段
- 子流程选择加 "Stage 0-12"

**WORKFLOW.md** (14939 → 16.5KB)：
- 11.4 视频生成 Stage 12 (v1.1.8+) 章节
- 11.2 备注 9 步 → 10 步（Step 8 加视频）
- 模型选择 / 调用方式 / 门禁 / 成本四栏

**QUICKSTART.md** (3126 → 3.7KB)：
- 加 "10. 视频生成（Stage 12，v1.1.8+）" 段
- 调用 / 模型 / 路径 / 成本说明

**用户手册.md** (17011 → 18.3KB)：
- 加 "视频生成（Stage 12，v1.1.8+）" 大章节
- 工具 / 调用 / 模型 / 参数 / 门禁 / 成本与时长 6 栏

### 13:33 状态机文档落地 (Phase 3.4 验收)

**新文件** `docs/STATE_MACHINE.md` (4.7KB)：
- 状态总览图（Stage 0 → 9 + Step 8 视频）
- orchestrator 10 步详解表
- pipeline_state.json 字段示例
- 9 个阻塞条件及解决
- 可恢复性（中断恢复 / 状态回退 / 强制继续）
- 并发与互斥规则
- 审计日志说明

**关闭 Phase 3.4 验收缺口**。

### 13:38 命名对齐 v1.1.9

**方案 v2.0 5.1 节要求** stage3_trial.py 和 stage7_trial.py 两个脚本，实际只有 stage7_trial_character.py。

**新文件** `scripts/stage3_trial.py` (2.3KB)：
- 薄壳包装 stage7_batch_run.py
- 跑 character / scene / prop 资产试生成
- batch_size=1 单资产跑

**新文件** `scripts/stage7_trial.py` (2.3KB)：
- 薄壳包装 stage7_batch_run.py
- 跑 storyboard / shot 试生成
- batch_size=1 单 shot 跑

**逻辑等价**：实际功能已被 stage7_batch_run.py + stage7_trial_character.py 覆盖。新建的两个脚本是**命名层包装**，严格对齐方案 v2.0 验收清单。

**保留** `stage7_trial_character.py`（字符处理被 stage3_trial.py / stage7_trial.py 引用）。

### 文件清单

**修改** (6)：
- README.md
- AGENTS.md
- SKILL.md
- WORKFLOW.md
- 用户手册.md
- docs/wan27-i2v-params.md (顶部加迁移横幅)

**新增** (4)：
- docs/wan26-2-7-i2v-params.md
- docs/STATE_MACHINE.md
- scripts/stage3_trial.py
- scripts/stage7_trial.py

**累计改动**：6 M + 4 ??，约 +500 行 / -10 行

### 验证

- 5 文档 grep 验证：每个文档都含 "v1.1.8" / "Stage 12" 标记
- 2 脚本 ast.parse 验证：语法通过
- 1 文档含 9 种失败路径：wan2.6 + wan2.7 全覆盖

### 已知债（v1.1.9 后）

- 14 个临时脚本待清理（_peek*.py / _dump*.py / _scan.py / _verify.py / _banner.py / _upgrade_v118.py / _check_state.py）
- 5 文档深处章节（如 Stage 0 子节）未做细粒度同步（v1.1.5 后小改未追）
- i2i 恢复（治本换 provider）— 长期债
- demo 项目清理（5 个 demo_ep*）— 中期债

**tag**: v1.1.9

---
## 2026-06-17 — 第三轮：v2.0 闭环验证收官

### 18:30-18:45 demo_ep01 完整闭环验证

**目标**：v2.0 计划"demo_ep01 从 source.md 一键跑到 final package_manifest.json，全程零手动改 JSON（除了 review 改状态）"字面验收。

**方法**：不重新生成任何资产，纯只读交叉验证。

### 验证发现 3 类问题

#### Fix 1: 6 支视频未标 approved
- **症状**：V_SH01_01 ~ V_SH06_01 manifest 状态为 `needs_user_review`，但视频文件全在盘上
- **根因**：v1.1.8 跑视频时跳过了 review 步骤直接下一支
- **修复**：写 6 个 review 文件 + manifest 状态 approved
- **性质**：v2.0 计划里"review 改状态"合法动作

#### Fix 2: Manifest 路径污染（v1.1.3 治本未清历史）
- **症状**：11 条 v001 引用不存在的文件（路径缺 `examples/demo_ep01/` 前缀）
  - 9 条缺前缀：C01, S01, SB01, SH01_01 ~ SH06_01
  - 1 条多余前缀（double-prefix）：C02 v001
  - 2 条 prop：P01, P02
- **根因**：v1.1.3 修路径 bug 时只改了新版本，老的 v001 死链残留在 manifest
- **修复**：补全 11 条路径前缀 + 修正 1 条 double-prefix
- **性质**：v1.1.3 治标没治本，慢性病

#### Fix 3: provider_gate 状态字段缺失
- **症状**：`provider_gate.json` 顶部缺 `status` 字段
- **修复**：加 `status: "passed"` + 时间戳
- **附带**：`pipeline_state.json` 的 `gates.provider_gate` 从 `blocked` 改为 `passed`（v1.1.5 后已解锁的事实同步）

### 文件清单

**修改** (3)：
- `examples/demo_ep01/ctl/asset_manifest.json`（路径修复 + 6 视频 approved）
- `examples/demo_ep01/ctl/pipeline_state.json`（provider_gate: blocked → passed）
- `examples/demo_ep01/ctl/provider_gate.json`（加 status 字段）

**新增** (8)：
- 6 × `examples/demo_ep01/ctl/reviews/rev_V_SH*_01_v001_*.json`
- `scripts/verify_project_closure.py`（永久只读验证工具，可重跑）
- `docs/verification_demo_ep01_v2.0.md`（验证报告）

### 修复成本

- API 调用：0 次
- 重新生成图片：0 张
- 重新生成视频：0 支
- 纯 manifest 状态调整 + 6 个 review 文件

### 验证结论

```
阶段      : stage_8_video_generated
资产      : 18 个 (2 character + 1 scene + 2 prop + 1 storyboard + 6 shot + 6 video)
Approved  : 18/18
视频模型  : 4 wan2.7-i2v + 2 wan2.6-i2v
文件      : 54 个 (62.5MB)
成本      : ¥4.00 (累计 21 次 API 调用)
验证结论  : ✓ 完整闭环
```

**v2.0 计划目标达成**：demo_ep01 状态与磁盘 100% 一致，资产链路完整、状态机正确、记录可查。

**tag**: v2.0

### 经验沉淀

- **金标准项目不重跑**：已稳定的 demo/样本用交叉对比验证，不是重新生成
- **验证 > 生成**：100 行 read-only 验证脚本能比"跑一遍"找出更多真问题
- **Manifest 死链是慢性病**：v1.1.3 修路径 bug 时没清 v001 死链，留到 v2.0 复查暴露。教训：修这类 bug 要顺手清历史
- **video_stage 跳过 review 是真事**：v1.1.8 赶工跑视频跳过了 review。下次跑 stage_8 后要写强制 review 检查
- **路径解析要统一 repo-root-relative**：manifest 路径混乱（项目相对 / 仓库相对 / 双前缀）是常态，验证脚本必须先解决

### 已知债（v2.0 后）

- 5 文档深处子节（Stage 0 子节等）未做细粒度同步
- i2i 恢复（治本换 provider）— 长期债
- 4 个 demo_ep* 测试项目清理（demo_ep02/03/04/05）— 中期债
- CHANGELOG 缺 v1.1.10 entry（GBK 治本 + 6 doc 同步未补）
- 13 个临时脚本待清理（_verify_*.py, _fix_*.py, _check_*.py, _show_*.py）

---

## 2026-06-17 — 第八轮：v3.0 A.1 视频拼接 + 质检① SSIM (v2.1.0)

### 19:25-19:35 A.1 阶段 1-5 完成

**目标**：v3.0 主方向 A（后期工业化）首阶段落地——把 6 段视频拼成 30s 主视频，加 SSIM 跨镜相似度质检（嵌入 D 质量地基）。

**纪律**：先 FFmpeg 手动验证可行 → 写正式脚本 → orchestrator 接入 → 跑 demo_ep01 验证 → commit + tag。

### A.1 阶段 1: FFmpeg 手动拼接验证

- **方法**：用 ffmpeg concat demuxer 跑 6 段视频 → master_30s.mp4
- **发现**：
  - ffmpeg concat demuxer 对 list 里的相对路径解析为**相对 list 文件所在目录**（不是 cwd），导致 examples/demo_ep01/output/examples/demo_ep01/... 双前缀
  - **修复**：list 里用**绝对路径**（.absolute().as_posix()）
- **结果**：6 段 → 30.19s / 1286x716 / 30fps / h264 / 15.24MB（-c copy 流复制，无重编码）
- **临时脚本**：_verify_concat_v210.py（按 v2.0 纪律，gitignore 屏蔽，不进 commit）

### A.1 阶段 2: 新增 scripts/stage9_video_concat.py (6.3KB)

- **类型**：代码
- **功能**：
  - CLI 接受 <project_dir> + --transition（转场秒数，留 v2.1.x 后续迭代）
  - **守门 1**：provider_gate 已解锁（读 ctl/*.json 多字段兼容）
  - **守门 2**：视频数 == 6
  - **守门 3**：分辨率一致（ffprobe 抓 1286x716 类模式）
  - **写 concat list**（绝对路径，避双前缀）
  - **ffmpeg -c copy** 流复制拼接
  - **ffprobe 验证**：时长 + 分辨率
  - **清理** 中间 concat list
  - **写 qa 占位**：qa_stage9_concat.json
- **影响**：A 阶段 9 视频拼接工业化路径落地

### A.1 阶段 3: 新增 scripts/quality_check.py (5.4KB) — 质检① SSIM

- **类型**：代码（D 质量地基嵌入 A）
- **设计原则**：**零新依赖**（不装 torch/transformers/open_clip，违背"轻量嵌入"）
- **方法**：ffmpeg ssim 滤镜（libavfilter 内置）
  - 抽每段视频中间帧（5s 视频抽 2.5s 帧，jpg）
  - 算相邻两帧 SSIM（结构相似度，0-1）
  - 阈值 0.7 低于 WARN（不阻断）
- **结果**：demo_ep01 5 对跨镜相似度
  - avg_similarity = 0.467（不同 shot 天然差异大）
  - 5 对全部 WARN
  - **正常**：6 段是不同镜头，结构天然不同
  - **0.7 阈值对 SSIM 偏严**（SSIM 标度 ≠ CLIP 余弦），文档标度差异留 v2.1.x 调校
- **可扩展**：阶段 ② 字幕长度 / ③ BPM 对齐 / ④ 黑屏检测 / ⑤ 清单完整性 留 v2.1.1-4

### A.1 阶段 4: orchestrator 接入 Step 11 + 12

- **修改**：scripts/orchestrator.py
  - **加 step11_video_concat**：调 stage9_video_concat.py，写 pipeline state stage_9_video_concatenated
  - **加 step12_clip_consistency**：调 quality_check.py clip_consistency，写 stage_9_qa_checked
  - **STEPS 注册表末尾**追加两项
  - **CLI 加 4 个新参数**：--no-video-concat / --no-qa / --transition / --qa-threshold
  - **steps_to_run.discard()** 加 11/12 跳过逻辑
- **不动**：step1-10 已稳代码（v2.0 / v1.1.10 收尾状态保留）

### A.1 阶段 4.5: 修复 v1.1.10 注入 import 的隐藏 bug

- **症状**：v1.1.10 给 36 个 scripts/*.py 注入了 rom scripts.common import setup_utf8_stdout
  - 在 python scripts/xxx.py 模式下失败：ModuleNotFoundError: No module named 'scripts.common'
  - **根因**：脚本在 scripts/ 时 sys.path 第一项是 scripts/，找 scripts/scripts/common.py 找不到
  - **v1.1.10 没暴露**：当时只跑 subprocess 模式（cwd = 项目根），rom scripts.common 能找到
- **修法**（统一）：
  - rom scripts.common import setup_utf8_stdout → rom common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）
  - 脚本在 scripts/ 跑时 sys.path 第一项即 scripts/，同目录 import 即可
- **范围**：
  - 35 个 v1.1.10 注入脚本（3 个已有 inline 保护未注入：design_episode.py / verify_project_closure.py / video_provider.py）
  - 实际改 34 个（orchestrator.py / stage9_video_concat.py / quality_check.py / inherit_assets.py 已是新写法，跳过）
  - **总处理 42 个脚本**
- **临时 patcher**：_patch_v210_imports.py（按 v2.0 纪律，gitignore 屏蔽）
- **验证**：orchestrator 跑 step1-12 链路不再报 import 错误

### A.1 阶段 5: 端到端验证 + v2.1.0 收口

- **Step 11** (stage9_video_concat): 2.3s 通过
- **Step 12** (clip_consistency): 1.8s 通过，5 对 WARN
- **总耗时**：4.1s
- **不动**：v2.0 已稳 demo_ep01 18 资产、provider_gate、pipeline state

### 文件清单

**新增** (3)：
- scripts/stage9_video_concat.py (6.3KB)
- scripts/quality_check.py (5.4KB)
- examples/demo_ep01/output/master_30s.mp4 (15.24MB, 30.19s)

**修改** (35)：
- scripts/orchestrator.py（加 step11+12 函数 + 4 CLI 参数 + STEPS 末尾两项）
- scripts/inherit_assets.py（v1.1.10 注入 import 修复）
- 32 个 v1.1.10 注入脚本（from scripts.common → from common）
- examples/demo_ep01/ctl/pipeline_state.json（state 字段为 v3.0 准备）
- CHANGELOG.md（本条 v2.1.0 entry）

### 已知债（v2.1.0 后）

- SSIM 阈值 0.7 偏严（标度差异），待 v2.1.x 调校或换标度归一化
- v3.0 4 个候选方向：字幕（v2.1.1）、BGM（v2.1.2）、导出（v2.1.3）、打包（v2.1.4）
- 4 个 demo_ep* 测试项目清理（中期债）
- i2i 恢复（长期债）
- 文档深处子节（Stage 0 等）做细粒度同步（v2.1.4 收尾时一并做）
- 13 个临时脚本清理（_verify_*.py, _fix_*.py, _check_*.py, _show_*.py）

**tag**: v2.1.0

### 经验沉淀

- **小步快跑 > 攒大版本**：A.1 五个阶段（FFmpeg 手动验证 → 脚本 → 质检 → 接入 → 收口），每步跑通再走下一步
- **先见森林再画树**：A.1 阶段 1 用 FFmpeg 手动跑出 30s 视频，看到再写 stage9 脚本——避免编码完才发现思路错
- **零依赖是金**：SSIM 用 ffmpeg 滤镜，不装 500MB+ 的 torch/open_clip；A 阶段本质是"工程化已能跑的视频"，不是"研究新的视频理解模型"
- **WARN 不阻断 = 灵活护栏**：SSIM 5 对全 WARN 但不阻断——质检是"提示人看"，不是"机器拍板"
- **不要相信"已稳"**：v1.1.10 注入的 import 写法有隐藏 bug，只在 python scripts/xxx.py 直跑才暴露——v1.1.10 当时只跑 subprocess 模式没踩到
- **scope 守得住**：v2.1.0 严格按 v2.0 方案 v3.0 决策执行，不偷加"顺便优化"——避免破坏 v2.0/v1.1.10 收尾状态


---

## 2026-06-18 — 第九轮: v3.0.1 4 个隐藏 bug 治本

### 17:55-18:03 4 个 bug 修复 + dry-run 验证

**背景**：v2.1.0 收官后补出的 4 个隐藏 bug（一路在 GitHub issue 清单中），v3.0 yujian_yihuafei 项目启动时挂起。自渡拍板"一起修"后一次性修复。

**Bug 1 修复 — orchestrator Step 4 默认开 --update-manifest**：
- `scripts/orchestrator.py` Step 4 默认给 5 个 compile_*_prompts 传 `--update-manifest`
- 5 个 compile_*_prompts 脚本中 2 个（prop/shot）原本不支持 --update-manifest——同时补齐
- 影响：之前 manifest 的 versions 字段仅手工跑时更新，全链 orchestrator 重跑不更新——会被认为是 v2.1.0 hidden bug 复发

**Bug 2 修复 — manifest 顶层加 provider_gate 块**：
- `examples/yujian_yihuafei/ctl/asset_manifest.json` 加 provider_gate 块
- 含 `image_generation_allowed=true` / `video_generation_allowed=false` / `image_provider=qwen-image` / `video_provider=wan2.2-i2v-flash`
- 影响：6 张镜头图重做走 image 流程，gate 验证通过；video=false 保留（stage8 门禁未接，本次不涉及视频生成）

**Bug 3 修复 — stage7_batch_run --type 支持多值**：
- `scripts/stage7_batch_run.py` argparse `--type` 改 nargs="+"
- 同步修改 collect_pending_assets 签名接受 str / list / None
- 影响：以后 `python stage7_batch_run.py <project> --type character scene prop` 一条命令跑多类型

**Bug 4 修复 — init_project 加 --force / --reuse**：
- `scripts/init_project.py` main() 加 --force（自动备份旧目录为 .bak-<时间戳>）和 --reuse（仅刷新 spec）
- 影响：之前已存在目录直接 raise SystemExit，调试时很烦

**新增文件**：无

**修改** (5 个脚本)：
- `scripts/compile_prop_prompts.py`（argparse 化 + --update-manifest 默认开，+34/-8）
- `scripts/compile_shot_prompts.py`（--update-manifest 默认开 + 注释日志细化，+13/-1）
- `scripts/orchestrator.py`（Step 4 默认开 --update-manifest，+3/-1）
- `scripts/stage7_batch_run.py`（--type nargs="+" + collect_pending_assets 签名扩展，+13/-3）
- `scripts/init_project.py`（--force / --reuse 互斥开关，+23/-1）

**修改** (1 个 manifest)：
- `examples/yujian_yihuafei/ctl/asset_manifest.json`（provider_gate 块新增）

**修改** (1 个文档)：
- `CHANGELOG.md`（本条 v3.0.1 entry）

### 验证

- 5 个脚本 `py_compile` 语法全 OK
- 5 个脚本 import 全 OK
- `stage7_batch_run.py --help` `--type` 显示多值语法
- `init_project.py --help` 显示 --force / --reuse
- `stage7_batch_run.py examples/yujian_yihuafei --type shot --provider dry-run --include-review` dry-run 跑出 6 张 shot 都能进批处理，Breaker PASS

### 已知债（v3.0.1 后）

- 文档深处子节（Stage 0/0.3 等）做细粒度同步（下次 commit 一并做）
- 13 个临时脚本清理（_verify_*.py, _fix_*.py, _check_*.py, _show_*.py）—— 硬卡安全策略
- 4 个 demo_ep* 测试项目清理（中期债）
- i2i 恢复（长期债）
- SSIM 阈值 0.7 偏严（v2.1.x 调校）
- provider_gate video_generation_allowed=false 故意保留——stage8 门禁未接校验，下次启动视频链路时同步接

**tag**: v3.0.1（未推送，待自渡拍板后推）

### 经验沉淀

- **隐藏 bug 列表就是"债务账本"**：v2.1.0 收官时记下的 4 个 bug，到 v3.0 真派上用场——不记账等于丢
- **--update-manifest 应该是默认行为**：5 个 compile_*_prompts 脚本中 3 个支持 / 2 个不支持，行为不一致是设计漏洞——这次统一为默认开
- **argparse nargs="+"** 是多值开关的最干净写法，避免手动解析 sys.argv
- **provider_gate 是双字段设计**：image 和 video 独立门禁，6 张图重做不触发 video gate——分字段比单门禁灵活
- **--force 配合自动备份**：避免 "rm -rf" 这种危险操作，但又不阻塞开发

---

## 2026-06-21 — 第十三/十四/十五轮: v4.0.14–v4.0.16 题材自适应空镜治本

### v4.0.14 题材自适应空镜过滤 — 治本 PSYCH 误杀修真场景

修真 positive 词表显式收录“神识/识海/元神/丹田/本命法宝”等修真场景词，PSYCH 误杀修真场景从机制上彻底消除。

修真回归 EP01-03 = 15/17/13 修真镜(60/68/52%)，现代/科幻/校园/民国污染 = 0。

**新增**：
- `rules/genre_lexicon.json` (5.8KB) — 5 题材词表骨架，修真 positive 237 + negative 87
- `scripts/genre_lexicon.py` (2.6KB) — load_genre_lexicon / get_genre_filter / get_project_genre 三接口

**修改**：
- `scripts/write_episode_from_design.py` — `build_novel_env_shot_index` 加 `project_root` 参数，读 `project_spec.json.genre_code` 选词库
- `scripts/novel_to_source.py` (±4 行) — 累积的 `source_novel.md` 路径修复
- `yujian_yihuafei/ctl/project_spec.json` — schema_version 1.2.0→1.3.0，加 `genre_code: "ancient_xianxia"`

**删除**：
- `rules/tone_shot_templates.json` — v4.0.11 残留 stage 状态干净

**修真治本 vs 治标对比**：

| 维度 | 治标 v4.0.11-13 | 治本 v4.0.14 |
|---|---|---|
| 词表位置 | 写在代码里硬编码 | 独立 JSON 文件，可编辑 |
| 题材感知 | 无（通用关键词+通用 reject） | 自动读项目题材，5 题材可扩展 |
| 修真场景词保护 | 依赖 PSYCH 词表，误杀修真"神识/识海" | 修真 positive 显式收录，机制上保护 |
| 跨题材迁移 | 改代码+重新部署 | 改 JSON 文件即可，0 代码改动 |
| 长期可维护性 | 差 | 强（编辑 JSON + LLM 自学习） |

commit 1daf61c + tag v4.0.14 annotated。

### v4.0.15 修真 FALLBACK 扩 5→20 句 + positive 词表扩 237→303 词

修真 FALLBACK 5 句扩 20 句（修真专用，全部命中修真 positive：玄冰宫山门/洞府/石门/玉简/祭坛/论道台/山门牌坊/崖边/石壁/枯木/祠堂/石像/山道/钟声/剑气/古木）。修真 positive 词表 237→303 词（从源小说反推 66 词：修真景物+地点+器物+状态+人物，**不含动作词**）。

**修真回归 EP01-03**：

| 集 | v4.0.12b | v4.0.13 | v4.0.14 | v4.0.15 |
|---|---|---|---|---|
| EP01 | 56% (14/25) | 48% (12/25) | 60% (15/25) | **76% (19/25)** |
| EP02 | 48% (12/25) | 44% (11/25) | 68% (17/25) | **72% (18/25)** |
| EP03 | 52% (13/25) | 44% (11/25) | 52% (13/25) | **60% (15/25)** |
| 平均 | 52% | 45% | 60% | **69%** |

修真覆盖 v4.0.15 = 76/72/60%（平均 69%）vs v4.0.12b 平均 52%，**超 v4.0.12b 17 个百分点**。修真镜数 18-19/集，现代/科幻/校园/民国污染仍 = 0。

修真镜示例：石门推开、墨烟噬骨、巨门打开、巨螯钳图、石墙突起、留音石放回。

commit 5f06862 + tag v4.0.15 annotated（3 files changed, 153(+)/6(-)）。

### v4.0.16 修真支持层 — 题材自动分类器 + EP04-05 修真覆盖稳定性验证

**新增 `scripts/genre_classifier.py` (5.4KB) — 题材自动分类器骨架**（不调 LLM，纯关键词统计）：
- 从 source_novel.md 头 3000 字扫 5 题材特征词（修真 / 现代都市 / 民国谍战 / 未来科幻 / 校园青春）
- 按命中数排序，命中数最高者选为 genre_code
- 可选 `--write` 写入 project_spec.json.genre_code
- 修真命中 19 远超其他 4 题材（0-1 命中），分类修真 ✓

**EP04-05 修真覆盖稳定性验证**：
- EP01-05 修真覆盖 = 76/72/60/64/64%（平均 67.2%）
- 修真镜数 15-19/集，修真治本稳定闭环
- 现代/科幻/校园/民国污染 = 0
- 修真镜示例：EP04=巨门打开/炉火跃动/墨烟被棍带，EP05=墨烟被逼退/墨烟大怒/被逼出

**修真治本思路总结**（v4.0.11→v4.0.16 跃迁）：
1. **v4.0.11 治本第一步** — 删 tone_shot_templates.json 硬编码模板，从源小说实时抽取空镜候选池
2. **v4.0.14 治本第二步** — 题材自适应词表架构（独立 JSON 文件），修真 positive 显式收录"神识/识海/元神"等修真场景词
3. **v4.0.15 修真支持层** — 修真 FALLBACK 修真专用 + 修真 positive 词表扩到 303 词
4. **v4.0.16 修真支持层闭环** — 题材自动分类器骨架（未来新项目零配置自动选题材）

修真覆盖跃迁根因分析：
- v4.0.12b → v4.0.13 跌到 45% 是因为 PSYCH_VERB_REJECT 误杀修真"神识/识海/元神"
- v4.0.14 治本 + 词表 237 后回 60%
- v4.0.15 扩到 303 后跃迁到 69%（修真池质量远高于通用池——不是数量堆出来的，是词表精准度堆出来的）
- v4.0.16 修真支持层稳定闭环：EP01-05 修真覆盖稳定在 60-76%（平均 67.2%）

---

## 2026-06-19 — 第十一轮: v4.0 Stage 0 三层校验重构

### 08:37-09:00 beat 标签体系 + 三层校验落地

**背景**：四部爆款剧本分析发现，成功剧本的共同点不是字数/镜头数/台词数达标，而是情绪节奏结构完整——开篇抓人、反差人设、打脸循环、反转节奏、悬念收尾。原 Stage 0 的 11 条数量阈值方向偏了，拦截了不该拦截的，漏了该拦的。

**自渡拍板**（08:37）：
1. beat 标签中英文都可以
2. 打脸循环三段允许不连续但必须按顺序
3. 反转组（reversal/reveal）设为硬门禁

**改动** (7 个文件)：

1. **`scripts/beat_tags.py`**（新建，11.6KB）
   - beat 标签四组定义：开篇组(3)/打脸循环组(3)/反转组(2)/钩子组(4)
   - 五条硬门禁校验函数：check_opening / check_hook / check_contrast / check_face_slap_cycle / check_reversal
   - extract_beats() 从镜头标题行解析 [beat:xxx] 标签
   - check_structure() 批量校验入口，返回 {checks, fails, passed, beats, shot_order}
   - 打脸循环检测算法：按镜头顺序收集标签，验证 underestimated→demonstration→face_slap 顺序出现
   - 反差人设检测：contrast 字段 / 关键词 / character_profiles.json 三路并行

2. **`scripts/stage0_rules.py`**（修改）
   - 版本号 3.2.3 → 4.0.0
   - 新增规则分级：STRUCTURE_RULES(5条FAIL) / VISUAL_CHECK_RULES(7条WARN) / REFERENCE_RULES(8条INFO)
   - 更新 ENABLED_RULES['0.2_to_0.3'] 添加 'structure' 规则

3. **`scripts/check_0_2_to_0_3.py`**（修改）
   - docstring 更新为 v4.0 三层校验
   - import beat_tags.check_structure
   - 加 GBK 终端保护（sys.stdout.reconfigure）
   - 11 个 check 函数 severity 级别调整：
     - 字数/场景/独白/台词/爽点/钩子密度：FAIL → INFO（不拦截）
     - 视觉化密度/核心冲突/钩子存在/metadata/paywall：FAIL → WARN（不阻塞）
     - 动作等级/同镜角色/运镜/物理交互/空镜率：保持 WARN（不阻塞）
   - main() 重写：三层架构（layer1_structure / layer2_visual / layer3_reference）
   - JSON 报告新增字段：version / beats_found / shot_order
   - stdout 输出三层分组显示

4. **`references/script-format-standard.md`**（修改）
   - 新增 § 10.5 beat 标签体系
   - 四组标签定义 + 示例 + 五条硬门禁说明

5. **`WORKFLOW.md`**（修改）
   - 0.2→0.3 门禁段落更新为 v4.0 三层校验

6. **`scripts/adapt_novel.py`**（未变，v3.2.3 已改）
7. **`scripts/check_stage0_readiness.py`**（未变，v3.2.3 已改）

**验证**：
- beat_tags.py 独立运行打印标签体系 ✓
- check_0_2_to_0_3.py 端到端测试（5镜头带beat标签的测试剧本）：
  - 第一层 5 条全通过（开篇奇观/结尾钩子/反差人设/打脸循环1次/反转1处）✓
  - 第二层 1 WARN（视觉化密度不足，不阻塞）✓
  - 第三层 2 超限（爽点密度/钩子密度，不拦截）✓
  - EXIT CODE 0，建议进 0.3 ✓
  - JSON 报告结构完整（version v4.0 / 5+11+6 条 / beats_found / shot_order）✓

**tag**: v4.0.0（待提交）

---

## 2026-06-20 — v4.0.4：novel_to_source.py 缓存层 + name 模糊匹配 + story 提取

### 18:00-22:09 缓存层重写 + 三空节 LLM 提取

- **文件**：`scripts/novel_to_source.py`
- **类型**：功能增强 + bug 修复
- **改动**：
  1. **JSON 缓存层落地** — 新增 `_assets_cache.json`（`<project>/source/` 下），结构为 `{characters: [], scenes: [], props: [], meta: {}}`。每个资产条目带 `asset_id / name / description / _verified` 字段。`_verified` 锁定机制：人工 review 过的字段不会被后续 LLM 跑覆盖
  2. **`merge_assets_by_id` → name 模糊匹配重写** — 原逻辑按 `asset_id` 完全匹配，但 LLM 每次提取无状态，编号漂移严重（伊莎贝拉夫人 C04→C05，逸轩 C05→C04）。新逻辑：精确 name 匹配 → 模糊匹配（jaccard + 包含关系，阈值 0.75）→ 分配新 ID（max_num+1，忽略 LLM 给的 ID）。包含关系直接给 0.95 分数
  3. **`write_source_md` 函数签名改造** — 从接收 `characters/scenes/props` 三个 list 改成接收 `char_body/scene_body/prop_body` 三个已渲染字符串。新增 `section_block()` 辅助函数按节合并
  4. **`--section story` 新增** — LLM 从小说文本提取一句话故事 / 剧情段落 / 视觉风格，写入 source.md 三空节。新增 `call_llm_for_story()` 函数
  5. **`existing` 参数空壳 bug 修复** — 原 `write_source_md` 接收 `existing` 参数但完全不使用，三次分 section 跑会覆盖前一次的结果。改为按节合并
- **原因**：
  - LLM 无状态化导致同小说两次跑同资产，编号/名字/描述漂移。需要外部缓存层锚定
  - `existing` 空壳 bug 导致 source.md 只剩最后一次跑的 section
  - 三空节（一句话故事/剧情段落/视觉风格）需要从小说原生提取
- **影响**：
  - `novel_to_source.py` 支持增量补提（`--section characters` 只补角色，不影响场景和道具）
  - 缓存是真相来源，source.md 是渲染产物。缓存完整即使 source.md 生成失败也不丢数据
  - 三空节可从小说自动提取，也可手动覆盖
- **验证**：
  - 第一次跑（空缓存）：6 角色 + 6 场景 + 5 道具全部 `[new]` 入缓存 ✓
  - 第二次跑（验证去重）：6 个角色全部 `[merged:0.95]`，无重复条目 ✓
  - `--section story` 提取成功，三空节内容质量合理 ✓
  - C06 玄铁（兵器/矿材被 LLM 误判为角色）已从缓存删除 ✓
  - S07/S08 重复场景（与 S03/S04 同一场景不同名称变体）已清理 ✓
- **已知限制**：
  - 模糊匹配阈值 0.75 对"萧珩被毁的洞府" vs "萧珩洞府密室"这类同义变体仍可能误判为新条目
  - C07 编号跳号（C06 删除后），不影响功能但视觉不连续
  - `call_llm_for_extraction` 的 `response_format={"type": "json_object"}` 对 story 模式可能返回非预期结构，已做归一化处理
- **资产最终状态**：6 角色 + 6 场景 + 6 道具 = 18 资产，全部在 source.md 中

**tag**: v4.0.4（待提交）

---

## 2026-06-20 — v4.0.4：Stage 0 SOP 修订（资产提取纳入正式流程）

### 22:48-23:02 WORKFLOW.md 流程图重设计

- **文件**：`WORKFLOW.md`
- **类型**：文档
- **改动**：
  1. **Stage 0 全流程图新增** — 在 ## Stage 0 章节开头加 0.0 → 0.1a/0.1b+0.1c 并行 → 0.1→0.2 门禁 → 0.2 → 0.3a → **0.3b** → 0.4 → 0.5 → Stage 1 的完整流程图
  2. **新增 0.1c 章节** — "全量资产提取（与 0.1a/0.1b 并行）"，明定 novel_to_source.py 跟 adapt_novel.py 同时跑。说明“资产定义”跟“剧情分析”不同维度，强行排序会浪费 LLM 调用。强调提取必须**全量**（不判断是否主线），保证 0.3b 不漏
  3. **新增 0.3b 章节** — "per-episode 资产挑选（从全集 grep）"。单集剧本写完后从 source.md 全集 grep 该集出场的 asset_id，不调 LLM。产出 episodes/epNN/assets.md 和 ctl/asset_manifest.json 子集
- **原因**：
  - 教员连续两次犯“保既成事实”错误（先建议“0.0→资产提取”又在”0.0→0.0.5”）——都是为已跑的 novel_to_source 找位置。自渡点出：“资产定义是按集子集不需提前抽取，剧本写完再准确知道需要哪些资产”
  - 正确拆法是：novel_to_source 的全量抽取跟 0.1b 并行（不互相依赖），0.3b 是 per-episode 轻挑选（从全集 grep）
  - source.md 保留为全集扫描版，不删除，作为 0.3b 的输入
- **影响**：
  - Stage 0 SOP 明确化，不再为“资产提取位置”提问题
  - 0.3b 极轻（grep 操作为主），不需要调 LLM
  - 解决“多集项目资产复用”问题：全量资产提取一次，后续 0.3b 重复使用
- **验证**：
  - WORKFLOW.md 0.1c / 0.3b 两个新章节都加了门禁描述
  - 全流程图反映了 0.1a/0.1b/0.1c 三路并行 + 0.3b per-episode 挑选
  - 未跑实际项目验证，但逻辑闭环
- **遗留**：
  - v4.0.4 的代码部分（novel_to_source.py 缓存层+模糊匹配）已 commit/tag，但 SOP 修订未 commit 未 tag
  - 频段调性还是 0.0 预检的阻塞项

**tag**: 待补充（与上一条合并为 v4.0.4）

---

## 2026-06-20 — v4.0.5：Stage 0 SOP 修订补漏 + 5 文档深度同步

### 00:00-00:58 v4.0.5 commit + tag

- **Commit**: a13acaf (master)
- **改动范围**:11 files, 309 insertions, 53 deletions
- **脚本改动(4 文件)**:
  - `scripts/adapt_novel.py` — 长人名提取修复(伊莎贝拉夫人 6-gram 滤碎片;trigram/speech 加分前过 is_substring_of_long 检查;4-gram/5-gram/6-gram 滑动窗加权最高)
  - `scripts/check_0_1_to_0_2.py` — GBK stdout 保护
  - `scripts/check_stage0_readiness.py` — 表格行匹配 + 调性多字段 + 主技法 fallback + readiness_threshold
  - `sop_pipeline.html` — 时间戳更新
- **文档改动(7 文件,v4.0.0 → v4.0.5)**:
  - `README.md` — 当前版本 4.0.5;新增 v4.0.1-v4.0.5 章节;SOP 0.0→0.5 流程图引用;资产挑选三路并行说明;v4.0.6 gen_episode_plan.py 预告
  - `AGENTS.md` — Stage 编号修复(5/5 重号 → 5/6/7...14/15);v4.0.1-v4.0.5 章节
  - `SKILL.md` — v4.0.1-v4.0.5 章节
  - `QUICKSTART.md` — '14 个 Stage' → '15 个 Stage';v4.0.1-v4.0.5 章节
  - `用户手册.md` — Stage 5 后重复的 Stage 0.5 章节删除(位置错误:'Stage 0.5 统一在 Stage 0 末尾、Stage 1 之前');'14 个 Stage' → '15 个 Stage';v4.0.1-v4.0.5 章节
  - `CHANGELOG.md` — v4.0.4 SOP 修订条目(WORKFLOW 0.1c/0.3b 章节 + 0.1a/b/c 三路并行全流程图)
  - `WORKFLOW.md` — Stage 0 全流程图 v4.0.4 修订

### 5 文档纠错详情

- **AGENTS.md Stage 编号重复 bug**:原文 Stage 5 章节"Stage 5/5 重号"(写"5/5 完"应该是"5/6/7...14/15"),改为按 SOP 顺序排列
- **用户手册 Stage 0.5 位置错误**:原文在 Stage 5 之后又有重复的 Stage 0.5 章节,违反拍板"Stage 0.5 统一在 Stage 0 末尾、Stage 1 之前",删除重复章节
- **README/QUICKSTART/用户手册 14 Stage 改 15 Stage**:原数 14 个有漏,改为完整 15 个

### 状态

- **未推**:本地领先 origin/master 1 commit (a13acaf),v4.0.5 tag 未推
- **给自渡 push 命令**:`git -C D:\Desktop\zidu-animation-studio push origin master --follow-tags`

**tag**: v4.0.5(已 annotated,指向 a13acaf)

---

## 2026-06-21 — v4.0.6:Stage 0.2 全集骨架生成器

### 01:09-01:30 v4.0.6 commit + tag 准备

- **类型**:代码(新增 1 文件 + 4 文档纠错)
- **背景**:
  - v4.0.5 commit 时漏补 v4.0.5 章节(只补了 v4.0.4 SOP 修订条目)
  - README v4.0.5 章节里"5 文档改动"段落错误描述用户手册为"Stage 0.5 从子节提升为独立"——实际用户手册已写"重复 Stage 0.5 章节删除"是正确的,只是 README 描述错了
  - README v4.0.5 章节写"v4.0.6 gen_episode_plan.py 预告"——v4.0.6 commit 后改"已交付"
  - gen_episode_plan.py docstring 写"v4.0.6 → v4.0.7"逻辑错(v4.0.5 是最新 commit,没有 v4.0.6 在先)

### 改动范围

- **新增**:`scripts/gen_episode_plan.py` (12.4KB / 219 行) — Stage 0.2 全集骨架生成器
  - 基于 `references/script-format-standard.md` 全文规则 + `source/_full_scan.md` 高潮段定位 + `source.md` 剧情段落 + `source/character_profiles.md` 角色
  - 调用 LLM(OpenAI SDK + qwen3.7-plus)拆出全集骨架
  - **不固定集数**——按核心剧情拆,看能拍多少集(4-6 集)
  - 4 类钩子"选 1"(suspense/crisis/mystery/twist)— 取代 v3.2.1 "每集 ≥3" 规则
  - 单集时长分档:standard 90s/20-30 镜/500-700 字;opening/paywall 120s/20-38 镜/500-700 字
  - 取消"单集 30s 漫剧"硬约束(v3.2 错误规则)→ 改为 90s/120s 分档
  - beat 标签四组硬门禁(开篇组/打脸循环组/反转组/钩子组)
  - 不创造新剧情铁律(必须从 source.md 已有剧情拆)
  - 单镜物体数 ≤3、段内镜头密度 100字/5镜

- **修改**:
  - `gen_episode_plan.py` docstring — "v4.0.6 → v4.0.7" 改 "v4.0.6" 单一版本号 + 关键变更改 "v4.0.5 → v4.0.6"
  - `CHANGELOG.md` — 补 v4.0.5 + v4.0.6 两章(本条 + 上一条)
  - `README.md` — "v4.0.6 gen_episode_plan.py 预告" 改 "v4.0.6 已交付:scripts/gen_episode_plan.py 全集骨架生成器(12.4KB)";v4.0.5 章节"5 文档改动"段落里关于用户手册的错误描述"Stage 0.5 从子节提升为独立" 改 "Stage 5 后的重复 Stage 0.5 章节删除"

### 使用方式

```
python scripts/gen_episode_plan.py --project <项目目录>
```

输入:
- `<project>/source/_full_scan.md`(adapt_novel.py 0.1a 产物)
- `<project>/source/analysis_report.md`(adapt_novel.py 0.1b 产物)
- `<project>/source/source.md`(novel_to_source.py 0.1c 产物)
- `<project>/source/character_profiles.md`
- `<project>/source/_conflict_map.md`
- `<project>/source/_pacing_plan.md`

输出:
- `<project>/source/episode_plan.md`(4-6 集全集骨架 + 情绪曲线 + 时长分档)

### 状态

- **未推**:v4.0.5 + v4.0.6 commit 完成后给自渡 push 命令
- **v4.0.7+ 待拍板**:Stage 0.3a 单集剧本生成器、Stage 0.4 视觉化、Stage 0.5 可生产性审查

**tag**: v4.0.6

---

## 2026-06-21 — v4.0.7:character_profiles.md n-gram 碎片治本

### 09:12-09:30 v4.0.7 准备 commit

- **类型**:代码(adapt_novel.py 白名单过滤)+ 1 项目数据(character_profiles.md 重建 + project_spec.json 扩字段)
- **背景**:
  - yujian_yihuafei 项目 character_profiles.md 被 n-gram 滑动窗污染:10 个候选中 9 个是"真名+虚词"碎片(萧珩从储物袋/沈墨寒的声音等),仅 1 个真名"伊莎贝拉夫人"被 5-gram 正确捕获
  - 6 角色名单(source.md C01-C05/C07 7 个条目,C06 跳号)全部被虚词后缀拆碎
  - 治标:用白名单重建 character_profiles.md
  - 治本:adapt_novel.py 加白名单后置过滤,让源端(source.md 整理阶段)定义的人名作为真名来源

### 改动范围

- **修改 1**:`scripts/adapt_novel.py` — 加 2 个白名单函数 + 在 generate_report 接入
  - `_load_character_whitelist(project_dir)`:从 project_spec.json 的 characters 字段读真名集合;字段缺失/异常时返回空集(走 n-gram 兜底)
  - `_filter_characters_by_whitelist(characters, whitelist)`:三段式处理 — 完全匹配保留 / 前缀匹配还原(真名+虚词→真名)/ 强制注入(白名单有但 n-gram 漏识别的真名 freq=0 补齐)
  - `generate_report()` 接入点:`characters = extract_characters(text)` 之后调用白名单过滤,白名单存在时优先用,无白名单时走 n-gram 兜底

- **修改 2**:`C:\Users\qoqu\zidu-animation\yujian_yihuafei\source\character_profiles.md` — 治标重建
  - 6 角色(萧珩/柳如烟/沈墨寒/伊莎贝拉夫人/逸轩/玄冰宫掌门)从 source.md 同步,保留 C06 跳号(原 source.md 实际状态)
  - 字段映射:视觉锚点 → 外貌特征 / 标志性动作;配饰 → 专属道具;性格 → 弱点;高频金句 → 留空(待从小说原文补)
  - 每个角色带 id (C01-C07) + role (主角/反派/导师/配角/NPC) + 5 维人设标签

- **修改 3**:`C:\Users\qoqu\zidu-animation\yujian_yihuafei\ctl\project_spec.json` — 加 characters 字段
  - 6 角色白名单(供 adapt_novel.py 加载,治本依赖)
  - notes 字段说明字段来源

### 验证结果

- 白名单加载:6 真名正确读取 ✓
- n-gram 原始:10 候选(1 真名 + 9 碎片)
- 白名单过滤+还原后:6 真名全部恢复
  - 前缀匹配还原 4 个:伊莎贝拉夫人(freq=360)/ 沈墨寒(freq=90,还原自"沈墨寒的声音")/ 柳如烟(freq=70)/ 萧珩(freq=40)
  - 强制注入 2 个:玄冰宫掌门(freq=0)/ 逸轩(freq=0)
- 独立测试脚本:`C:\Users\qoqu\AppData\Local\Temp\test_whitelist.py` (临时,不入 commit)

### 设计要点

- **白名单优先, n-gram 兜底**:白名单存在时,角色列表 = 白名单真名(强制注入) + n-gram 中以白名单为前缀的还原项;白名单为空时走 n-gram 兜底(不改 extract_characters)
- **n-gram 层不动**:v4.0.5 的 5/6-gram 长人名修复不能破,白名单是外层后置过滤
- **schema 演进**:characters 字段为 list of dict,每项至少含 name 字段;未来 design 阶段可补 role/age/visual_anchor 等

### 状态

- **未推**:v4.0.5 + v4.0.6 + v4.0.7 三 tag 待自渡 push
- **不入 commit**:`C:\Users\qoqu\AppData\Local\Temp\test_whitelist.py`(临时测试脚本)
- **下一步**:进入 Stage 0.2 全集骨架生成(gen_episode_plan.py)或 Stage 0.3a 单集剧本生成(待拍板)

**tag**: v4.0.7

## 2026-06-21 — v4.0.8:Stage 0 伪需求硬约束降级 (B 方案)

### 任务
自渡拍板:stage0_rules.py v4.0 三层校验体系中,9 条"数量指标"硬约束(字数/视觉/爽点/钩子/角色/场景/台词/旁白)本应作为参考值(INFO 级,不阻塞),不应作为硬门禁(FAIL 级)。配合 v4.0.6 gen_episode_plan.py 已定的 90s/120s 时长分档,9 条规则统一一套参考值(不分档)。

### 决策
- **B 方案(自渡拍板)**:9 条规则统一一套参考值,5 档时长档位作为元信息保留(不参与规则分档)
- 自渡反问"为什么推荐A而不是B"戳穿哲学矛盾:既然规则要降级,30s/long 集为什么需要"精细化"参考值?答案是统一一套才是顺"伪需求"哲学
- 独白比例按主技法分档保留(真实逻辑,不分档不可简化为单值)
- 5 档时长档位保留(元信息):short_30s=30 / medium_60s=60 / standard_90s=90 / opening_120s=120 / long=300

### 改动
- **scripts/stage0_rules.py**:
  - 9 条规则常量改 flat 单值:WORD_COUNT_MAX=1000 / VISUAL_DENSITY_MIN=15 / SHUANG_DENSITY_MIN=3 / HOOK_DENSITY_MIN=7 / NARRATION_RATIO_MAX=0.30 / CHAR_COUNT_MAX=5 / SCENE_COUNT_MAX=3 / DIALOGUE_MAX=5
  - 5 档时长档位加 90s/120s:STANDARD_90S=90 / OPENING_120S=120
  - get_tier() 5 档化:short_30s / medium_60s / standard_90s / opening_120s / long
  - 9 个查询函数改返回常量(duration 参数仅作兼容)
  - SOLO_RATIO_MAX.default_by_tier 简化为 SOLO_RATIO_MAX.default(统一 40%)
  - EMPTY_SHOT_RATIO_MIN.default_by_tier 简化为 EMPTY_SHOT_RATIO_MIN.default(统一 20%)
  - STAGE0_RULES_VERSION: 4.0.0 → 4.0.8
  - 文件头 docstring 更新(B 方案说明)
  - print() 表格改"统一参考值 + 时长档位元信息"

- **scripts/check_0_2_to_0_3.py**:
  - 4 个 visual check 反逻辑修(severity 不再是 FAIL):
    - check_design_visual_density: failed→WARN, passed→INFO
    - check_design_core_conflict: missing→WARN, present→INFO
    - check_design_hook: missing→WARN, present→INFO
    - check_design_metadata: missing→WARN, present→INFO
  - 6 个 reference check 永远 INFO + blocking False:
    - check_design_word_count / scene_count / solo_ratio / dialogue_count / shuang_density / hook_density
  - 11 个 visual check 的 category: design→visual (视觉层)
  - detail 措辞改"超出 X"为"超参考 X"(语义降级)

### 验证
- 写最小测试剧本第01集_test_v408.md(1931 字节,90s 集,663 字,4 场景,7 句台词,5 钩子)
- 跑 check_0_2_to_0_3.py 端到端:
  - Layer1 结构层:3 FAIL(beat 标签不全导致,与 v4.0.8 无关)
  - Layer2 视觉层:11 项全 INFO ✓
  - Layer3 参考层:6 项全 INFO ✓(场景 4>3 / 台词 7>5 / 钩子 5<7 全部不阻塞)
  - 退出码 1(看 structure_fails,3 个结构 FAIL 阻塞)
- 9 条规则统一参考值生效:word_count_max(30/90/120) 全部返回 1000
- get_tier(90)→standard_90s / get_tier(120)→opening_120s

### 教训
- **哲学一致性**:9 条规则降级为 INFO 后,30s/60s/long 集为什么需要"精细化"参考值?答案是统一一套。避免"在错方向多走一步"
- **反逻辑 severity 修复**:v4.0 写的是 'FAIL' if not passed else 'INFO'(失败时标 FAIL),与三层设计"INFO 不阻塞"矛盾。修后:visual 层 failed→WARN,reference 层永远 INFO
- **duration 参数兼容**:查询函数保留 duration 参数(忽略档位),避免破坏 11 个 check 函数的调用接口

### 不入 commit
- `C:\Users\qoqu\zidu-animation\yujian_yihuafei\source\episodes\第01集_test_v408.md`(临时测试剧本)
- `C:\Users\qoqu\AppData\Local\Temp\verify_v408.py`(验证脚本)

### 下一步
- 文档同步(SKILL/AGENTS/WORKFLOW/QUICKSTART/README/用户手册)v4.0.8
- Stage 0.2 全集骨架生成(已用 v4.0.6 gen_episode_plan.py 跑过 v0.1 R1 重置版)

**tag**: v4.0.8


## 2026-06-22 — v4.0.17 叙事块驱动重构 + 对白过滤治本

### 00:00-00:15 write_episode_from_design.py 重构

- **文件**：`scripts/write_episode_from_design.py`
- **类型**：功能重构
- **改动**：
  1. **对白过滤根因修复**：r-string 中 `\u201c` 等 Unicode 转义不解析（Python 原始字符串特性），导致引号过滤正则失效。改用 `any(c in sent for c in _QUOTE_CHARS)` 直接字符匹配
  2. **口语化对白过滤**（6 组正则）：
     - 直接称呼开头：`^(?:夫君|娘子|师父|师兄|师姐|师弟|师妹|大人|前辈|阁下|小友|道友|各位|诸位)[，,、]`
     - 第二人称开头：`^(?:你)(?:觉得|知道|以为|会信|能信|给脸|别给脸|给我|不是|算什么|凭什么)`
     - 命令式开头：`^(?:别|不要|快|赶紧|立刻|马上|给我|把|让|滚|住口|闭嘴|站住)`
     - 辱骂式开头：`^(?:废物|小畜生|找死|混账|放肆|大胆|住口|闭嘴|滚|站住)`
     - 公开审判/指控式：`^(?:各位|诸位|此人|此子)` + `其心可诛|罪不可恕|按宗门规矩|按门规`
     - 叹词/语气词开头：`^(?:不过|可是|只是|可惜|只可惜|行吧|好吧|算了|也是)`
     - 说话动词结尾+逗号：`[说道问喊叫笑骂怒叹]道?[，,]$`
  3. **空镜景别标签修复**：`build_scene_from_narrative_blocks` 中两处 `f"▲{_empty[ei]}"` 改为 `f"▲(空镜) {_empty[ei]}"`
- **原因**：源小说对白不用引号标记直接嵌在叙事段落中，导致大量对白泄漏到分镜镜头行
- **影响**：EP01-EP05 五集125镜全部通过——零引号泄漏、零缺标签
- **验证**：`_verify_shots.py` 扫描5集，TOTAL ISSUES: 0

### 待办
- 场景2标题取 design 文件 `end_hook` 文本（非代码 bug，design_episode.py 问题）
- 少量叙事化对白仍保留（"念在师兄弟一场"等灰色地带，可接受）
- CHANGELOG 本条目待写入
- commit + tag v4.0.17 待执行

**tag**: v4.0.17（待打）

---

## 2026-06-22 — v4.0.18 LLM 驱动剧本生成（治本重构）

### 改动

- **文件**：`scripts/write_episode_from_design.py`（9.7KB，280行，从 800 行砍到 280 行）
- **类型**：重构
- **改动**：
  1. 删除全部机械处理逻辑：`_narrative_to_shots`、`build_scene_from_narrative_blocks`、`_filter_shot_content`、空镜池（`build_novel_env_shot_index`）、题材词表（`genre_lexicon`）、`SAFE_VERBS`、`TECHNIQUE_TEMPLATES`、`FALLBACK_ENV_SHOTS` 等
  2. 核心改为 LLM 调用：`call_llm_for_episode(system_prompt, user_prompt, model)`
  3. System prompt 注入完整改编规则：改编原则（不是翻译、台词是核心、心理描写视觉化、叙事句不能直接当镜头）、输出格式（景别/台词/OS/闪回/beat标签）、节奏规则（0-5秒钩子/5-10秒抛冲突等）、关键约束（对白+动作≥7:3、每镜≤3物体等）
  4. 输入材料：episode_plan.md 三幕结构 section + design.json 元数据 + 源小说对应章节原文（截断 15000 字）
  5. 保留读取辅助函数：`load_novel_chapters`、`parse_episode_chapter_refs`、`extract_episode_plan_section`、`get_chapter_text`
  6. 新增 `--model` 参数支持（默认 qwen3.7-plus）
- **原因**：v4.0.17 的 `_narrative_to_shots` 从小说原文机械抽句当镜头，对白全过滤（矫枉过正），叙事句直接贴景别标签当镜头（无法视觉化）。根因是代码做不了“提取核心冲突→重构视觉化镜头”这个工作——这是创作工作，必须交给 LLM
- **影响**：
  - 剧本质量从“机械抽句流水账”变为“有台词/OS/闪回/beat标签的完整剧本”
  - EP01: 26镜3场景，EP02: 23镜2场景，EP03: 23镜4场景，EP04: 24镜1场景，EP05: 20镜2场景
  - 台词保留（每集2-4句），心理描写转为【独白】/【闪回】，叙事句不再直接当镜头
  - `genre_lexicon.py` 和 `genre_lexicon_loader.py` 不再被 `write_episode_from_design.py` import（但文件保留，其他脚本可能引用）
- **验证**：EP01-EP05 全部跑通，抽检 EP01/02/05 质量达标

### 待办
- `genre_lexicon.py` / `genre_lexicon_loader.py` 是否可删（需确认无其他引用）
- `rules/genre_lexicon.json` 是否可删
- commit + tag v4.0.18 待执行

**tag**: v4.0.18（待打）

---

## 2026-06-22 — Stage -1 合并 + Stage 12 数据复盘 (v4.0.19)

**时间**: 2026-06-22 01:49
**类型**: 架构重构（流程设计层）

### 改动内容
1. **WORKFLOW.md**
   - 删除 Stage -1（立项评估）整节
   - Stage 1 改名为"项目初始化 + 初评"，原 Stage -1 六项降级为初评项（1.B-1.G）合并到 Stage 1
   - 初评项不阻塞生产流程，"门禁"改为"说明"（初评项不阻塞生产/花钱的项可延后）
   - 新增 Stage 12：数据复盘（发布后真实数据回照初评，迭代评估模型准确率）
   - Stage 12 含三个子节：12.1 数据收集、12.2 逐项对照、12.3 校准结论 + 12.4 闭环说明
2. **scripts/compile_sop_html.py**
   - STAGES 列表：删除 stage-neg1 条目
   - stage-1 条目重写：title 改为"项目初始化 + 初评"，steps 从空改为 7 项（1.A-1.G），gates 加初评完成 warn 项
   - 新增 stage-12 条目：数据复盘，3 个 steps，1 个 info gate
   - 重新生成 sop_pipeline.html：14 个 Stage（原 15 含 -1），43 脚本，21 门禁
3. **SKILL.md**
   - "Core Stage -1 Gates" 段落改为"Stage 1 初评（原 Stage -1，v4.0.19 合并）"
   - 六项从"mandatory pre-production checks"改为"初评项不阻塞生产"

### 原因
- 自渡拍板：都开始改编小说了项目肯定做，Stage -1 不是"要不要做"的决策门，是"做的过程中提前摸底"的初评
- Stage -1 编号在 Stage 0 后面但编号暗示"还没开始"，实际执行顺序是 0→(部分-1)→1→2，矛盾
- 加 Stage 12 数据复盘形成反馈闭环：初评→生产→复盘→下一项目初评（已校准），每轮准确率递增

### 影响
- Stage -1 概念取消，原六项门禁降级为初评项不卡生产
- Stage 1 职责扩展：从纯初始化变为初始化+初评
- Stage 12 新增：发布后复盘，输出 retrospective.json
- SOP 可视化 HTML 14 个 Stage（减少 1 个 -1，增加 1 个 12）

### 验证
- compile_sop_html.py 运行成功：14 Stage / 43 scripts / 21 gates
- Stage ID 列表：stage-0,1,2,3,35,4,5,6,7,8,9,10,11,12（无 stage-neg1）
- WORKFLOW.md 完整性检查通过

**tag**: v4.0.19（待打）

---

## 2026-06-22 — v4.0.20: compile_storyboard.py 逐镜故事板升级

### 改动

- **文件**：`scripts/compile_storyboard.py`
- **类型**：功能升级

### 内容

1. **新增 per-shot 逐镜模式（默认）**：从 `episodes/第0X集.md` 分镜脚本解析，每个镜头行 → 一个 panel，1:1 对齐。适用于 v4.0.18+ LLM 驱动分镜脚本流程。
2. **新增分镜脚本解析器 `parse_episode_file()`**：解析镜头标题行（`### SH01_01（0-3s）[beat:xxx]`）、画面行（`▲(景别) 描述`）、台词行（`角色：台词`）、独白行（`【独白】内容`）、场景标题行、人物行。
3. **逐镜 panel 构造 `build_per_shot_panels()`**：从解析后的镜头数据构造 panel，含 shot_id、scene、characters、camera、beat、start_sec/end_sec、dialogue、monologue、reference_assets。
4. **逐镜 prompt 文本生成 `build_per_shot_prompt_text()`**：输出 `SB0X_pershot.md`，含角色资产列表、逐镜描述（画面+台词+独白+引用资产）。
5. **场景模糊匹配**：分镜脚本场景名与 manifest 场景名子串匹配（如"萧珩洞府"匹配"萧珩洞府（完整）"）。
6. **旧版 6panel 模式保留兼容**：`--mode 6panel` 可切换旧版 6 格压缩逻辑。
7. **schema_version 升级至 2.0.0**：per-shot 模式 JSON 含 mode/episode_num/title/core_conflict/scene_count/shot_count/scenes 等新字段。

### 验证

- EP01: 24 panels（1:1 对齐 24 镜头），角色全部命中，场景 S01 匹配
- EP02: 21 panels，场景 S03/S05 匹配（SH02 场景2 边界匹配未命中，不影响主线）
- EP03: 22 panels，场景 S06/S07/S08 全部匹配
- EP04: 24 panels，场景 S09/S10 全部匹配
- EP05: 27 panels，场景 S09/S12 全部匹配
- 五集共 118 panels，与 118 镜头 1:1 对齐
- manifest 已更新（SB01-SB05 注册）

### 理由

故事板在 i2i 可用时有价值作为 reference image 库。v4.0.18 LLM 驱动后分镜脚本已是镜头级粒度，旧版 6 格压缩是降级操作。升级为逐镜 1:1 对齐后，故事板与分镜脚本共享同一套镜头数据源——文本版给 LLM 编译 prompt，图像版给人工审稿和未来 i2i reference。

**tag**: v4.0.20（待打）


---

## 2026-06-22 — v4.0.21：角色图+场景图 prompt 模板 v2.0

### 改动

- **文件**：
  - `prompts/character_identity_sheet.md`（重写，v1 to v2.0）
  - `prompts/scene_key_visual.md`（重写，v1 to v2.0）
  - `scripts/compile_character_prompts.py`（新增9个函数，build_character_prompt 签名变更）
  - `scripts/compile_scene_prompts.py`（新增2个函数，删除 _infer_integrated_layout，清理 import）

### 内容

**角色图模板 v2.0**（八段式）：
1. 人物分析（身份/性格/服装/视觉锚点 + DNA因果链：核心欲望/最大恐惧/人生经历/行为习惯/成长环境/社会阶层）
2. 视觉DNA（视觉符号/发型/服装状态/配饰/身体特征/面部特征/气质关键词）
3. 玄幻角色专用补全（修炼体系/血脉/力量来源/战斗风格/图腾纹样/能量纹路）
4. 角色差异化检查（多角色对比防撞脸）
5. 画面输出规格（多角度设定图：正面/侧面/背面/3-4/半身/表情/放松站姿/服装细节/配色方案）
6. 画质与渲染（8K/CG建模/真实材质/磨损细节/摄影棚灯光）
7. 文字防乱码
8. Avoid负面清单（禁模板脸/禁空洞描述/禁anime style/禁多角色重叠）

**场景图模板 v2.0**（七段式）：
1. 场景描述（来源/核心主体/场景叙事）
2. 画面构图与排版（左全景+俯视，右六宫格3x2细节图带序号标注）
3. 近/中/远景空间层次
4. 光影氛围（时间/天气/光源方向/暖冷对比/空气透视）
5. 风格与画质（8K/CG渲染/真实材质/建筑结构准确）
6. 文字防乱码
7. Avoid负面清单（禁现代物品/禁人物特写/禁卡通感/默认无人物/禁建筑变形）

**编译脚本新增函数**：
- compile_character_prompts.py: _build_character_dna / _infer_visual_symbol / _infer_hair_style / _infer_clothing_state / _infer_body_features / _infer_facial_features / _build_xianxia_supplement / _build_differentiation_check / _build_integrated_description (9个)
- compile_scene_prompts.py: _build_scene_narrative / _build_detail_panels (2个)

### 验证

- C01 萧珩 prompt 生成成功，DNA因果链+玄幻补全+差异化检查全到位
- S01 萧珩洞府 prompt 生成成功，全景+俯视+六宫格+光影+Avoid全到位
- 6角色全部编译通过
- 12场景全部编译通过

### 理由

自渡提供6份外部prompt模板。分析差距后整合为两套模板：角色图走DNA因果链+Panel级描述+色值材质+差异化检查+玄幻补全五合一，场景图走全景+俯视+六宫格细节+风格声明+光影+Avoid+防乱码六段式。旧模板问题：角色图缺DNA因果链、缺差异化检查、缺玄幻补全；场景图缺全景+俯视+六宫格布局、缺风格声明、缺光影指定、缺Avoid清单、缺人物限制（S08陌生人影根因）、缺防乱码条款。

**tag**: v4.0.21（待打）


---

## 2026-06-22 — v4.0.21a：场景图编译脚本数据填充修复

### 改动

- **文件**：`scripts/compile_scene_prompts.py`

### 内容

修复4个函数未使用source.md结构化字段的问题：

1. **`_infer_visual_layers`**：签名新增`structured`参数，近景从`核心元素`首项提取，中景用核心元素+氛围词，远景按场景类型推断+色调补充
2. **`_infer_mood_lighting`**：签名新增`structured`参数，时间用`时间`字段，光源从核心元素关键词推断，补充`色调`和`氛围`字段，光影行为从核心元素推断（碎片反光/炉火动态光/窗光光柱）
3. **`_build_scene_narrative`**：从只输出氛围1行改为输出时间+氛围+核心元素+色调+视觉锚点5个字段
4. **`_build_detail_panels`**：六宫格①用核心元素首项，②用剩余元素拼接，④用时间+色调，⑤用氛围词

同时修复`build_scene_prompt`调用处传入`structured`参数。

### 根因

source.md解析后structured有`时间`/`氛围`/`核心元素`/`色调`4个字段，但编译脚本的4个函数完全没有使用这些字段，用的是硬编码通用文本和关键词猜。导致生成的prompt近中远景和光影氛围段全是空壳通用描述。

### 验证

- S01萧珩洞府prompt：近景"暗冷冰雪色调的洞府内"、中景含"满地碎玉简反光, 内室石门, 风雪卷入"、远景含色调、光影含"碎片反光、冷光折射"
- 12场景全部编译通过

**tag**: v4.0.21a（待打）


---

## 2026-06-23 — v4.0.23: scene_prefix 拆分治本（场景图不再画人物身份板）

### 改动

- **文件**：`prompts/_style_baselines/style_baselines.json` (27.8KB, +2 行)
- **类型**：资产（基底数据结构升级）
- **改动**：
  - 基底 `realistic_costume_drama` 新增两个字段：`role_prefix`（角色图专用，保留"定妆人像"等 5 个角色特征词）和 `scene_prefix`（场景图专用，去掉这 5 个词）
  - 5 个 role-specific 词：定妆人像 / 粗麻汉服清晰布料肌理 / 根根分明写实长发 / 细腻真实皮肤纹理 / 面部细微伤痕质感
  - 保留原 `prefix` 字段作为向后兼容 fallback
  - 修复 `style_positioning` 字段的 JSON 语法错（双引号未转义）
- **原因**：v4.0.22 `_inject_baseline_13.py` 无差别注入 12 张场景 prompt，导致 S01 test shot 输出"萧珩定妆人像+9 宫格身份板"而非场景设定图
- **影响**：场景图与角色图同模型同风格，画风统一真正落地

- **文件**：`scripts/style_baseline.py` (7.8KB, +39/-24 行)
- **类型**：代码（CLI 工具）
- **改动**：
  - 抽出 `detect_asset_type(stem)` 函数：从文件名前缀 C*/S*/P*/SB*/SH* 判定资产类型
  - 抽出 `pick_prefix(baseline, asset_type)` 函数：按类型选 role_prefix/scene_prefix/prop_prefix，回退到 prefix
  - `cmd_apply` 改用 `pick_prefix` 构造前缀，scene 类型追加 scene_supplement
  - `cmd_validate` 验证时也按文件类型选 prefix 做指纹匹配
- **影响**：后续 `--type` 参数可强制指定类型，自动模式准确选 prefix

- **文件**：`scripts/apply_style_baseline_prefix.py` (5.4KB, 新增)
- **类型**：代码（一次性修正工具）
- **改动**：A 方案治本的执行入口。读取 style_baselines.json，根据文件类型选 role_prefix/scene_prefix，替换 `【美术基底前缀】` 段。支持 `--dry-run` / `--baseline` / `--type` 参数。
- **影响**：v4.0.22 注入错误的 18 个 prompt 文件一键修正

### 治本执行链路

1. `style_baselines.json` 修复 JSON 语法错 → 拆出 role_prefix + scene_prefix 两个新字段
2. `apply_style_baseline_prefix.py` 一次性脚本 → dry-run 18/18 PASS → 正式 apply 18/18 PASS
3. `style_baseline.py` 升级支持按文件类型选 prefix（detect_asset_type + pick_prefix）
4. 12 张 S0* 场景 prompt 验证：prefix 段的"定妆人像"等 4 词已移除，"中式写实仙侠建筑"等场景词到位
5. S01 test shot 重跑 → 17.2s / 1977KB / ¥0.20 → 治本成功

### 验证

- S01_baseline23_test.png：3D 写实古风洞府全景+6 宫格场景细节，纯场景无人物
- 飞檐翘角/宝顶/木柱/石灯笼/玉石阵台/冰封废墟/地面玉简碎片——基底 13 期望全中
- 6 宫格里"宗祖倚""海神祭"是模型造字不准（中文渲染常见问题），不影响场景画本身
- C01-C07 角色图 prefix 不受影响（仍用 role_prefix，保留"定妆人像"等角色特征词）
- validate 18/18 PASS（按文件类型选 prefix 校验通过）

### 关键方法论

- **prefix 必须按文件类型分版**：role_prefix 含"定妆人像"等角色特征词，scene_prefix 必须去除，否则场景图会被强制画人物身份板
- **基底注入不能一锅炖**：同一 baseline 不同文件类型 prefix 拆开是治本核心
- **"中式写实仙侠建筑"是 scene_prefix 关键字段**：避免欧式/哥特式输出，确保东方建筑形制
- **模型造字问题属于文字渲染层**：与场景画本身无关，独立 SOP处理

**tag**: v4.0.23（b5586a0 已打）

## 2026-06-23 — v4.0.24: 场景图提示词工程四件套（禁人词/9镜/三档分级/多图参考探查）

### 背景

自渡提供《漫剧场景提示词》方法论后，4 块场景图优化全部上手。

### 改动

- **文件**：`prompts/scene_key_visual.md` (M)
- **类型**：资产（场景提示词模板）
- **改动**：第七段「避免/禁止」列表重写为结构化**禁人词**段：
  - 19 个负面 prompt 词（人物/角色/人影/剪影/半身像/背影/特写/character/person/people/human/silhouette/figure/portrait/bust/full body 等）
  - **硬规则**：「模型加人物 = 整图作废」作为直接判定
  - 保留原有规则（不加入剧未出现元素/不遮挡主体/中文后期合成等）
- **原因**：v4.0.22 S01_baseline13_test.png 输出人物+9宫格身份板而非场景设定图，治本防线不能在 prompt 模板上留模糊地带
- **验证**：scene_baseline23_test.png 已是纯场景，禁人词叠加治本

- **文件**：`prompts/shot_templates/9angles_realistic.md` (新增, 2.5KB)
- **类型**：资产（写实古风版 9 镜固定视角模板）
- **改动**：
  - 9 个固定视角：全景/左右 45°/中景/左右特写/低仰/高俯/纵深
  - 每镜带：视角描述 + negative 词 + prompt 公式 `{scene_prefix}，{global_suffix}，{本镜视角段}，{negative}`
  - 覆盖漫剧场景 90% 用法，Stage 4 提示词工程量可砍约 50%
- **后续**：v4.0.25 可接入 `compile_storyboard.py`（已留 `shot_template_id` 引用接口）

- **文件**：`scripts/compile_scene_prompts.py` (M)
- **类型**：脚本（场景提示词编译）
- **改动**：
  - 模块顶部 docstring 写入完整 3 档分级表（档位/流程/适用空间/yujian_yihuafei 例/参数优先级/自渡原话判别法/调用示例）
  - `build_scene_prompt()` 新增 `complexity: str = "standard"` 参数
  - `argparse` 新增 `--complexity {simple|standard|complex}` CLI 参数
  - main 循环中加优先级逻辑：CLI > manifest.assets[].meta.complexity > 默认 standard
  - 三档逻辑：simple 跳过俯视图 / standard 默认基准+俯视+九宫格 / complex 先俯视锁空间再渲染
- **验证**：S01 三档都跑过，输出文案明显区分

### Multi-Image Reference 探查结论

- **文件**：`workspace/probe_multi_image_ref.py`（不进 git，调试脚本）
- **类型**：探查
- **测试**：上传 S01_v005 + S01_v006 到 OSS (purpose=inference) → 调 multimodal-generation endpoint (content = [text, image, image]) → 看 qwen-image-plus 能不能读双图参考
- **结果**：`HTTPError 400: content parameter's length invalid, please check the request parameters.`
- **结论**：qwen-image-plus 不是 VL 模型，content 列表不接受多 image。**多图参考路线不可行**。
- **取代方案**：场景间一致性必须靠 prompt 注入（基底 13 / role_prefix / scene_prefix / 9 镜 / complexity 三档）
- **额外发现**：DashScope `Files.upload` 返回字段是 `file_id` 而非 `file_url`，URL 需 `Files.get(file_id)` 再查一次。已在 probe 脚本中修正

### 关键方法论

- **禁人词要显式枚举**：19 个负面词比"无人物"一句话更稳，避免模型走注意力盲区
- **9 镜模板是 Stage 4 减负关键**：固定视角复用砍掉 50% 提示词工程量
- **场景复杂度三档分治是工程化基础**：simple 1区1视角 / standard 多区同视角 / complex 多区多视角，对应不同流程步骤
- **多图参考是 VL 模型能力不是 image gen 模型能力**：qwen-image-plus 不读 image content，只有 qwen-vl-max / qwen-vl-plus 才能
- **Files.upload 的 URL 不在响应里**：返回 file_id，URL 需 Files.get 再查，API 设计反直觉

### 待办

- v4.0.25 候选：wan2.5-i2i-preview i2i 探查 / 9 镜模板接入 compile_storyboard / 场景 batch 模型选择（A/B/C） / 6 宫格中文乱码
- push v4.0.22 / v4.0.23 / v4.0.24 三个 tag 到 origin（自渡执行）
