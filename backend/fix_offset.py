#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
p = r"C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\backend\internal\api\workflow_templates.go"
with open(p, "r", encoding="utf-8") as f:
    src = f.read()
# 场景错开 2 列 -> 3 列 (避免跟角色 3 重叠)
old1 = "X:           x + 2*assetColOffset,\n\t\t\tY:           y,\n\t\t\tWidth: presetNodeW, Height: presetNodeH,\n\t\t\tMetadata: map[string]interface{}{\"stage_id\": \"stage_3b\""
new1 = "X:           x + 3*assetColOffset,\n\t\t\tY:           y,\n\t\t\tWidth: presetNodeW, Height: presetNodeH,\n\t\t\tMetadata: map[string]interface{}{\"stage_id\": \"stage_3b\""
assert old1 in src, "scene pattern not found"
src = src.replace(old1, new1)
# 道具错开 4 列 -> 6 列 (避免跟场景 3 重叠)
old2 = "X:           x + 4*assetColOffset,\n\t\t\tY:           y,\n\t\t\tWidth: presetNodeW, Height: presetNodeH,\n\t\t\tMetadata: map[string]interface{}{\"stage_id\": \"stage_3c\""
new2 = "X:           x + 6*assetColOffset,\n\t\t\tY:           y,\n\t\t\tWidth: presetNodeW, Height: presetNodeH,\n\t\t\tMetadata: map[string]interface{}{\"stage_id\": \"stage_3c\""
assert old2 in src, "prop pattern not found"
src = src.replace(old2, new2)
with open(p, "w", encoding="utf-8") as f:
    f.write(src)
print("done: scene 2->3 col, prop 4->6 col")
