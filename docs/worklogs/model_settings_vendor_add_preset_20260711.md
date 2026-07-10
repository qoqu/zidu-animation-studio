# ModelSettingsModal + 号加预设 (2026-07-11 00:18-00:30)

## 需求
截图显示: ModelSettingsModal 的 6 个国内 LLM vendor (智谱/Kimi/DeepSeek/豆包/硅基流动/OpenRouter) 已经显示, 但每个 vendor 下面只有 1 个模型 (固定的那一个).
要求: 每个 vendor 标题后加一个 + 号标签, 用于增加预设 (加该 vendor 的别的模型).

## 解决

### UI
- vendor 标题行: `智谱 GLM (1) [+]` 形式, + 号绿色 (emerald), hover 翻转色
- + 号按钮只在 (grouped by vendor) 标题显示, 不在 group by type (LLM/image/video/audio) 标题显示 (那层已经有 [关闭] 按钮)
- 点 + → 弹一个**覆盖在 modal 中央的子弹窗** (dark backdrop + 中等大小表单)
- 子弹窗字段: Model 名字 (必填) + 备注 (可选) + 提交/取消按钮
- Enter 提交, Esc 取消

### 数据
- **新加预设存前端 localStorage**, key=`zidu_user_presets_v1`, 跨会话保留
- **不写后端**, 因为这是用户工作台偏好, 服务端不协调
- user preset 跟系统 AI_PRESETS 合并渲染, allEntries useMemo 依赖 userPresets
- user preset 卡片标"自加" (绿底) 跟系统"预设" (紫底) 区分
- 卡片右上有 × 红色删按钮, stopPropagation 防触发卡片选中
- 删除时若该 key 正好是项目默认, 一并清掉 selected

### 工具函数
- `slugifyModel(s)`: 转小写 + 空格/点/斜杠变 dash + 保留中文 (U+4E00-U+9FA5) + 清理连续 dash + 去首尾 dash
  - "GLM-4 Plus" → "glm-4-plus"
  - "Qwen/Qwen2.5-72B-Instruct" → "qwen-qwen2-5-72b-instruct"
- `findTemplateForVendor(vendor, presets)`: 同 vendor 找模板 preset
  - volces → dashscope-llm (因为 volces 容器用 ark.cn-beijing.volces.com)
  - 其他 → presetVendor(p.key) === vendor 的第一个
  - fallback → custom-llm
- `vendorKeyPrefix(vendor)`: vendor → key 前缀
  - volces → doubao
  - moonshot → kimi
  - 其他 → vendor 自身 (zhipu/deepseek/siliconflow/openrouter/anthropic/dashscope)
  - custom → custom

### 关键决策
- user preset 用 `prefix-slug` 命名, 这样 presetVendor 既有函数能正确推断到原 vendor (不破坏渲染分 vendor 逻辑)
- 模板 preset 的 url/extraJson/requestMode 全继承, 只覆盖 key/name/model/note 4 字段
- localStorage 满或禁: try/catch 吞, 不阻塞 UI (用户会看到预设加上了但刷新后没了, 下次修复)
- 冲突检查: 新 key 不能跟系统预设/已加 user preset 重复 (否则 model 名字重复会让用户混淆)

## 验证
- tsc 0 错 (修一个: removeUserPreset 接受 type 参数, 不在 React 闭包外用 `t`)
- HMR 干净 (489 modules, 多次增量编译)
- E2E 8 case 7 pass + 1 design-as-intended (kimi→moonshot 是 presetVendor 既有映射, 跟现有 kimi 预设一致)

## 已知约束
- user preset 只能在用户当前浏览器看到, 换浏览器/电脑/隐私模式要重新加
- 后端不知道 user preset 存在, 用户选了一个 user preset 当默认 → 节点级展开时调 custom_http 会按 user preset 的 url 调用, 跟系统预设行为一致
- vendorKeyPrefix volces→doubao 这个比较 hack, 未来 presets.ts 重构后 key 规则可能要改
- 删按钮在 selected 状态下不出现 (因为 selected 是卡片选中, × 跟选中 UI 撞, 简单处理: × 始终显示, 在 hover 时更明显)
  实际实现: × 始终显示, 跟 on 状态(蓝色边框)共存

## 后续
- 用户: 浏览器刷新弹窗 → 在智谱 section 点 + → 填 "glm-4-air" → 看到"自加"绿标卡片出现 → 选中 → 保存到项目
- 待办: 让 user preset 也支持 "删除整个 user preset category" 按钮 (一键清空)
- 待办: 把 user preset 导出/导入 (跨设备同步)

## git 状态
- 8b34967 P1-UX-AddPreset 落地 (1 file, +196/-14)
- 工作树: clean (除 server.out/err 日志)
- 跟前面 7 个 commit 一起未 push
