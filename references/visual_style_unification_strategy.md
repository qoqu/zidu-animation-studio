# 画风统一治本方案 v1.0 (v4.0.22)

## 一、问题诊断

2026-06-22 yujian_yihuafei 项目沉没成本 **¥15.60** 教训：4+ 小时在 prompt/model 之间交叉试错才治本画风分裂问题。

**画风分裂三类根因**：

1. **模型不统一**——角色图用 `qwen-image-plus-2026-01-09`（3D 写实），场景图错用 `qwen-image-2.0`/`wan2.6-t2i`（2D 动画/2D 国漫）
2. **prompt 体系割裂**——角色 prompt 只写人物，场景 prompt 只写环境，没有共用统一美术基底
3. **光影/材质/色彩逻辑脱节**——3D 写实 CG vs 2D 二次元 vs 2D 国漫平涂，三套完全不同的渲染标准

## 二、治本总策略

**「美术基底三统一」**：

| 维度 | 治本动作 |
|---|---|
| **模型统一** | 项目级锁定同一图像模型（推荐 `qwen-image-plus` 裸名），跨 Stage 禁止切换 |
| **基底统一** | 立项时从 13 套标准美术基底中选 1 套，所有 prompt 自动注入该基底 prefix + global_suffix + negative + scene_supplement |
| **光影统一** | 基底内置"光影基底 + 材质基底 + 色彩基底 + 渲染基底"四套标准，跨角色/场景/分镜/视频共用 |

## 三、13 套美术基底

详见 [`prompts/_style_baselines/style_baselines.json`](../prompts/_style_baselines/style_baselines.json) 与 [`visual_style_baselines.md`](./visual_style_baselines.md)。

**六大类细分**：

1. **日系 TV 动画**（基底 1-2）：标准赛璐璐 / 吉卜力剧场版
2. **少年漫画**（基底 3-4）：Jump 彩漫 / 少女漫画
3. **韩式条漫**（基底 5-6）：现代薄涂 / 厚涂写实
4. **国风漫剧**（基底 7-8）：二次元国风 / 水墨彩漫
5. **复古胶片/影视漫**（基底 9-10）：90 年代 OVA / 电影感写实
6. **扁平插画漫**（基底 11-12）：扁平日系 / Q 版卡通
7. **真人写实国风**（基底 13）：古装剧真人摄影级写实国风

## 四、Stage 0.0 预检阻塞门禁（v4.0.31 前移）

**门禁逻辑**（v4.0.22 新增；v4.0.31 前移至 Stage 0.0 预检阶段）：

1. **Stage 0.0 预检阶段**必须从 13 套基底中选 1 套，与频段、调性同级作为交互阻塞项（Stage 0.0 第 6 项）
2. 记录到 `project_spec.json.style_baseline`
3. 必跑 `scripts/style_baseline.py validate --project <path>` 自检
4. 任何角色/场景/道具/分镜/视频 prompt 文件，**强制包含所选基底 prefix**（否则 FAIL）
5. 跨 Stage 切换基底 = 警告，可由 user override 但需记录理由

**门禁位置**：
- **v4.0.31 起**：Stage 0.0 预检（**阻塞**门禁第 6 项；频段、调性、基底三级交互）
- Stage 1 第 4 项 `style_baseline_locked` 降级为**二次自检**（默认通过，引用 Stage 0.0 已选字段）

**v4.0.31 决策理由**：
- 基底是**画面风格**的源头——应与**调性（情感基调）**同阶段确认
- Stage 0.0 已锁频段 + 调性，再锁基底 = 立项完整参数集
- 避免 Stage 3 母图生成时才发现基底未选（重做沉没成本）

**v4.0.19 决策保留**：「初评不阻塞生产」原则——Stage 1 第 4 项降级为二次自检，Stage 0.0 阻塞是更上游的把关。

## 五、CLI 工具使用

```bash
# 列出 13 套基底
python scripts/style_baseline.py list

# 显示某套基底详情
python scripts/style_baseline.py show realistic_costume_drama

# 自检项目所有 prompt 是否含所选基底
python scripts/style_baseline.py validate --project C:\Users\qoqu\zidu-animation\yujian_yihuafei

# 注入基底前缀到指定 prompt 文件
python scripts/style_baseline.py apply --project ... --baseline realistic_costume_drama --file prompts/formal_prompts/C01_key_visual.md
```

## 六、当前 yujian_yihuafei 落地

**选定基底**：`realistic_costume_drama`（古装剧真人摄影级写实国风基底）

**理由**：
- 项目题材"国产 3D 仙侠番剧"（自渡 13:34 拍板）—— 基底 13 的"中式写实仙侠 + 古风真人"风格同源
- 已用 `qwen-image-plus` 跑出 3D CG 渲染结果（v007），与基底 13 风格匹配
- 角色图 C01-C05+C07 自渡已 approved

**落地步骤**：
1. ✅ JSON 结构化完成（`style_baselines.json`）
2. ⏳ 注入基底 13 prefix + suffix + negative 到 6 角色 + 12 场景 prompt（18 文件）
3. ⏳ 升级 SKILL.md / CHANGELOG.md / stage0_rules.py
4. ⏳ commit + tag v4.0.22
5. ⏳ 自渡执行 git push

## 七、未来项目强制流程

**新项目立项**：

1. 题材 → 6 大类 → 具体基底（13 选 1）
2. 写 `project_spec.json.style_baseline = "<baseline_id>"`
3. 所有 prompt 文件从源头注入基底 prefix
4. 跨 Stage 切基底 = 警告 + 需 user override
5. **禁止**项目运行中跨基底切模型（除非 user 拍板）

## 八、历史教训

| 日期 | 事件 | 沉没成本 | 教训 |
|---|---|---|---|
| 2026-06-22 v002 | 场景图首跑（wan2.6-i2v 错用） | ¥2.40 | i2v/i2i 模型不混用 |
| 2026-06-22 v003 | qwen-image-2.0 偏 2.5D 动画 | ¥1.20 | 模型与基底不匹配 |
| 2026-06-22 v004-v005 | 改 prompt 无效 | ¥2.40 | 当 prompt 怎么改风格都不变，先怀疑模型 |
| 2026-06-22 v006 | 切 wan2.6-t2i 偏 2D 国漫 | ¥2.40 | 模型分裂画风 |
| **合计** | | **¥8.40** | **基底锁定应在 Stage 1 一次性定** |

## 九、附录

- 13 套基底完整定义：[`style_baselines.json`](../prompts/_style_baselines/style_baselines.json)
- 13 套基底可读模板：[`visual_style_baselines.md`](./visual_style_baselines.md)
- CLI 工具：[`scripts/style_baseline.py`](../scripts/style_baseline.py)
- 立项门禁：[`rules/stage0_rules.py`](../rules/stage0_rules.py)（v4.0.22 新增第 7 门禁）
- 当前项目应用：[`yujian_yihuafei/`](../../../Users/qoqu/zidu-animation/yujian_yihuafei/)
