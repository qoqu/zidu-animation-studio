#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同步 addV4Connections 的循环范围跟 addV4Nodes 一致."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

p = r"C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\backend\internal\api\workflow_templates.go"
with open(p, "r", encoding="utf-8") as f:
    src = f.read()

# image/video 从 3 -> 5
src = src.replace(
    'for i := 1; i <= 3; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: "storyboard", To: imageKey(i)',
    'for i := 1; i <= 5; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: "storyboard", To: imageKey(i)',
)
src = src.replace(
    'for i := 1; i <= 3; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: imageKey(i), To: videoKey(i)',
    'for i := 1; i <= 5; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: imageKey(i), To: videoKey(i)',
)
src = src.replace(
    'for i := 1; i <= 3; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: videoKey(i), To: "post"',
    'for i := 1; i <= 5; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: videoKey(i), To: "post"',
)
# 场景 2 -> 3
src = src.replace(
    'for i := 1; i <= 2; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: "style_baseline", To: sceneKey(i)',
    'for i := 1; i <= 3; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: "style_baseline", To: sceneKey(i)',
)
# 道具 2 -> 3
src = src.replace(
    'for i := 1; i <= 2; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: "style_baseline", To: propKey(i)',
    'for i := 1; i <= 3; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: "style_baseline", To: propKey(i)',
)
# 场景入 storyboard 2 -> 3
src = src.replace(
    'for i := 1; i <= 2; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: sceneKey(i), To: "storyboard"',
    'for i := 1; i <= 3; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: sceneKey(i), To: "storyboard"',
)
# 道具入 storyboard 2 -> 3
src = src.replace(
    'for i := 1; i <= 2; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: propKey(i), To: "storyboard"',
    'for i := 1; i <= 3; i++ {\n\t\tt.Connections = append(t.Connections, TemplateConnSpec{\n\t\t\tFrom: propKey(i), To: "storyboard"',
)

with open(p, "w", encoding="utf-8") as f:
    f.write(src)
print("done")
