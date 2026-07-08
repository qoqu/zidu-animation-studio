#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重写 addV4Nodes 为算法自适应布局. 一次性替换函数体."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

PATH = r"C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\backend\internal\api\workflow_templates.go"

with open(PATH, "r", encoding="utf-8") as f:
    src = f.read()

# 标记起止: func addV4Nodes ... 到 addV4Connections 之前
START = "func addV4Nodes(t *TemplateBlueprint) {"
END = "func addV4Connections(t *TemplateBlueprint) {"

i = src.find(START)
j = src.find(END)
assert i >= 0 and j >= 0, f"marker not found: i={i} j={j}"

new_func = '''func addV4Nodes(t *TemplateBlueprint) {
\t// 2026-07-08 重构: 从硬编码 X/Y 改为算法自适应布局.
\t// 同类节点 (角色/场景/道具/镜头图/视频) 列内自动换行, 最多 layoutMaxXL 列.
\t// 列间距 80, 行间距 160 — 留够给分道连线穿过.
\tconst (
\t\tlayoutGapX  = 80.0  // 列间距 = 节点宽 200 + 80 留白
\t\tlayoutGapY  = 160.0 // 行间距 = 节点高 80 + 80 给连线弧度
\t\tlayoutMaxXL = 5     // 同类最大列数, 超过自动换行
\t)
\t// layoutXY 计算第 i 个同类节点的位置, 列满自动换行.
\tlayoutXY := func(i, maxCols int, yBase float64) (x, y float64) {
\t\tcol := i % maxCols
\t\trow := i / maxCols
\t\treturn float64(col) * (presetNodeW + layoutGapX),
\t\t\tyBase + float64(row)*(presetNodeH+layoutGapY)
\t}
\tconst (
\t\tyOrigin = 0.0    // 起点链 Y
\t\tyRole   = 240.0  // 角色 Y
\t\tyScene  = 240.0  // 场景 Y (同行, 错开列)
\t\tyProp   = 240.0  // 道具 Y (同行, 错开列)
\t\tyStory  = 700.0  // 故事板 + 镜头图 Y
\t\tyVideo  = 940.0  // 视频 Y
\t\tyPost   = 1180.0 // 后期 / 字幕 / 终版 Y
\t)
\tconst assetColOffset = presetNodeW + layoutGapX // 280, 错开一列

\t// Row 1: 起点链 (script → episode_plan → style_baseline), Y=0 (顶部)
\tt.Nodes = append(t.Nodes,
\t\tTemplateNodeSpec{
\t\t\tKey: "script", Type: node.TypeScript,
\t\t\tTitle: "📖 小说→剧本", X: 0, Y: yOrigin,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_0", "episode": 1},
\t\t},
\t\tTemplateNodeSpec{
\t\t\tKey: "episode_plan", Type: node.TypeEpisodePlan,
\t\t\tTitle: "🎬 集级大纲", X: presetNodeW + layoutGapX, Y: yOrigin,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_0_5"},
\t\t},
\t\tTemplateNodeSpec{
\t\t\tKey: "style_baseline", Type: node.TypeStyleBaseline,
\t\t\tTitle: "🎨 资产清单", X: 2 * (presetNodeW + layoutGapX), Y: yOrigin,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_2"},
\t\t},
\t)
\t// Row 2: 角色 (3 个) — 列内自动换行, 扩展到 6/9/12 不撞
\tfor i := 1; i <= 3; i++ {
\t\tx, y := layoutXY(i-1, layoutMaxXL, yRole)
\t\tt.Nodes = append(t.Nodes, TemplateNodeSpec{
\t\t\tKey:         roleKey(i),
\t\t\tType:        node.TypeCharacter,
\t\t\tTitle:       roleTitle(i),
\t\t\tX:           x,
\t\t\tY:           y,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_3a", "role_index": i, "is_template": true},
\t\t})
\t}
\t// Row 3: 场景 (3 个) — 同行 Y=240, X 错开 2 列避免跟角色重叠
\tfor i := 1; i <= 3; i++ {
\t\tx, y := layoutXY(i-1, layoutMaxXL, yScene)
\t\tt.Nodes = append(t.Nodes, TemplateNodeSpec{
\t\t\tKey:         sceneKey(i),
\t\t\tType:        node.TypeScene,
\t\t\tTitle:       sceneTitle(i),
\t\t\tX:           x + 2*assetColOffset,
\t\t\tY:           y,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_3b", "scene_index": i, "is_template": true},
\t\t})
\t}
\t// Row 4: 道具 (3 个) — 同行 Y=240, X 错开 4 列避免跟角色/场景重叠
\tfor i := 1; i <= 3; i++ {
\t\tx, y := layoutXY(i-1, layoutMaxXL, yProp)
\t\tt.Nodes = append(t.Nodes, TemplateNodeSpec{
\t\t\tKey:         propKey(i),
\t\t\tType:        node.TypeProp,
\t\t\tTitle:       propTitle(i),
\t\t\tX:           x + 4*assetColOffset,
\t\t\tY:           y,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_3c", "prop_index": i, "is_template": true},
\t\t})
\t}
\t// Row 5: 故事板 (Y=700) — 单独一行, 资产层都汇入它
\tt.Nodes = append(t.Nodes,
\t\tTemplateNodeSpec{
\t\t\tKey: "storyboard", Type: node.TypeStoryboard,
\t\t\tTitle: "🎞️ 故事板", X: 0, Y: yStory,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_4"},
\t\t},
\t)
\t// Row 5.5: 5 镜头图 (Y=700, X 从 1 列开始避免压 storyboard)
\tfor i := 1; i <= 5; i++ {
\t\tx, y := layoutXY(i-1, layoutMaxXL, yStory)
\t\tt.Nodes = append(t.Nodes, TemplateNodeSpec{
\t\t\tKey:         imageKey(i),
\t\t\tType:        node.TypeImage,
\t\t\tTitle:       imageTitle(i),
\t\t\tX:           x + assetColOffset,
\t\t\tY:           y,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_5", "shot_index": i, "is_template": true},
\t\t})
\t}
\t// Row 6: 5 视频 (Y=940) — X 对齐 image
\tfor i := 1; i <= 5; i++ {
\t\tx, y := layoutXY(i-1, layoutMaxXL, yVideo)
\t\tt.Nodes = append(t.Nodes, TemplateNodeSpec{
\t\t\tKey:         videoKey(i),
\t\t\tType:        node.TypeVideo,
\t\t\tTitle:       videoTitle(i),
\t\t\tX:           x + assetColOffset,
\t\t\tY:           y,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_6", "shot_index": i, "is_template": true},
\t\t})
\t}
\t// Row 7: 后期 → 字幕 → 终版 (Y=1180, X 顺延到视频末端后)
\tpostX0 := 5*(presetNodeW+layoutGapX) + assetColOffset
\tt.Nodes = append(t.Nodes,
\t\tTemplateNodeSpec{
\t\t\tKey: "post", Type: node.TypePost,
\t\t\tTitle: "🎬 后期", X: postX0, Y: yPost,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_7"},
\t\t},
\t\tTemplateNodeSpec{
\t\t\tKey: "subtitles", Type: node.TypeSubtitles,
\t\t\tTitle: "💬 字幕", X: postX0 + presetNodeW + layoutGapX, Y: yPost,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_8"},
\t\t},
\t\tTemplateNodeSpec{
\t\t\tKey: "concatenate", Type: node.TypeConcatenate,
\t\t\tTitle: "🎯 终版", X: postX0 + 2*(presetNodeW+layoutGapX), Y: yPost,
\t\t\tWidth: presetNodeW, Height: presetNodeH,
\t\t\tMetadata: map[string]interface{}{"stage_id": "stage_9"},
\t\t},
\t)
}

'''

# 保留 addV4Connections 之前的换行
new_src = src[:i] + new_func + src[j:]

with open(PATH, "w", encoding="utf-8") as f:
    f.write(new_src)

print(f"replaced {i}..{j} ({j-i} bytes) -> {len(new_func)} bytes")
print(f"file size: {len(src)} -> {len(new_src)}")
