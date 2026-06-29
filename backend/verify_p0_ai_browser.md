# P0-AI 浏览器层验证步骤

URL: http://localhost:3000/canvas/bc08fa94-f411-4f95-9fc7-c1214d0ac56c
后端: 8080 (v5.0.0-dev-P0-AI)
前端: 3000 (Next.js dev)

## 节点数据
- 节点 1 (image, 712bc541): prompt="a cute cat on red sofa"
- 节点 2 (storyboard, b5dd3518): prompt="镜头描述:猫从沙发跳下,慢动作"

## 5 块 UX 验证清单

### P0-AI-1: AI 一键生成
1. 画布加载完成 (右上有"+ 新建"按钮)
2. 点节点 1 (image, 猫)
3. 节点右上角或边缘应出现绿色 "AI 一键生成" 按钮 (v3 标签 P0-AI-1)
4. 点击按钮 → 弹 NodeActions 面板
5. 在 NodeActions 里:
   - 模型下拉显示 4 个 image provider (qwen-image-2.0 / qwen-image-plus / qwen-image-max / mock-t2i)
   - 选择 `mock-t2i` (稳定 0 成本)
   - prompt 框预填 "a cute cat on red sofa"
   - 点 "一键生成" 按钮
6. 观察右下角 TaskPanel (P0-AI-4):
   - 状态: pending → running → succeeded (mock 约 100ms)
   - 任务面板显示 cost=0¥ / duration
7. ✅ 块 1+4 一并验证完

### P0-AI-2: 5 字段自动填 (针对 storyboard 节点)
1. 关闭 NodeActions 面板
2. 点节点 2 (storyboard)
3. 重新打开 NodeActions
4. 验证:
   - prompt 自动从 metadata.prompt 读出 "镜头描述:猫从沙发跳下,慢动作"
   - 下方应有 5 字段输入框 (camera / shots / duration / notes / dialogue)
   - 这 5 个字段是 storyboard 节点类型的"标准字段",但**默认从 metadata 读不到**(你没填过)
   - 这是预期: prompt 能自动填,其他 5 字段是空,用户输入后会写回 metadata
5. ✅ 块 2 验证完

### P0-AI-3: @图N 引用
1. 关闭 NodeActions
2. 点节点 2 (storyboard) 重新打开
3. 在 prompt 输入框上方/下方应看到图例区
4. 图例区应显示 "📎 [图1] 猫" (或类似标签,引用节点 1)
5. 点击图例项 → prompt 输入框自动插入 "@图1" (或对应占位符)
6. prompt 现在是: "镜头描述:猫从沙发跳下,慢动作 @图1"
7. ✅ 块 3 验证完

### P0-AI-4: SSE 任务面板 (跟着 P0-AI-1 一起验,见上)
- TaskPanel 在画布右下角浮动
- 实时显示 task 状态变化 (不需要刷新)
- 完成后显示 cost / duration / output_url
- 点关闭按钮可隐藏

### P0-AI-5: 分类模型选择器
1. 点节点 2 (storyboard) 打开 NodeActions
2. 选类型对应模型 (storyboard 是 image 类型)
3. 模型下拉应分组显示 (用 <optgroup>):
   - 📷 图像: qwen-image-2.0 / qwen-image-plus / qwen-image-max / mock-t2i
   - 🎬 视频: ...
   - 🤖 LLM: ...
   - 🔊 音频: ...
4. 选 qwen-image-plus (cost=0.2¥)
5. 点生成 (注意这次会调真百炼,可能会失败显示 error,这是真问题不是 P0-AI-5 bug)
6. 观察 TaskPanel 显示的 cost (如果成功 ≈0.2¥)
7. ✅ 块 5 验证完 (模型分类显示,选了能用)

## 已知 UX 边界 (非 bug)
- 浏览器可能因 SSRF 拦掉,需走 xb guide shield-allow (本地默认放行,远程 OpenClaw 会拦)
- 真模型可能因百炼限流失败,error 透传到 task.error,这是设计预期
- mock-t2i 永远 0 成本秒成功,用来验链路最稳

## 5 块全过后的判断
- 全过 → P0-AI 完整闭环,提 commit
- 某块挂了 → 截图 + console 错误发我,我定位修
