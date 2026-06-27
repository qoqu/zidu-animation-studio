# 道具关键视觉 Prompt 模板

```text
为道具 {asset_id} / {name} 生成 16:9 道具参考图 / 关键视觉图。
道具来源：{source_ref}

核心主体：{prop_subject}

材质色泽：
{material_and_color}

造型与状态：
{shape_and_condition}

视觉锚点（必须可识别）：
{visual_anchor}

环境与光影（极简）：
{environment_and_lighting}

风格与质感：
{style_and_rendering}

限制：
- 不加入剧本未出现的人物、其他道具、文字、logo 或水印。
- 保持单一主体居中或三分构图，背景干净（避免杂物抢镜）。
- 不出现中文文字、字幕、标签。
- 道具磨损/做旧细节必须可识别（划痕、磨秃、泛黄、折痕等）。
- 若描述中含人物局部（手、衣角），仅显示该局部，不要扩展为全身。

═══════════════════════════════════════════════════
美术基底注入（v4.0.32 新增；自动消费 project_spec.style_baseline）
═══════════════════════════════════════════════════
基底风格前缀：{style_prefix}
场景/道具共用补充：{scene_supplement}
全局风格后缀：{style_suffix}
全局反冲突后缀：{global_suffix}
风格负向提示：{style_negative}
反冲突负向：{global_negative_anti_conflict}
```
