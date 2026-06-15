# 六格综合故事板 Prompt 模板

输入：剧本段落、已审批角色资产、已审批场景资产。

```text
请参考我上传的 approved 角色图和 approved 场景图，生成一张 16:9 可直读综合故事板 / 导演分镜板。

这张图是后端视频生成的核心依据，不是最终海报、不是角色设定图、不是场景母图。必须清楚表达资产继承、镜头顺序、画面动作、机位、光影、节奏、音频/转场提示。

剧情：
{source_excerpt}

可用角色资产：
{approved_character_assets}

可用场景资产：
{approved_scene_assets}

整体版式：
- 顶部项目栏：项目名、段落名、时间段、镜头数量、总时长。
- 左侧锚点区：本段使用的角色正脸/全身/关键姿态、主场景缩略图、关键 VFX/道具、极简机位路线图。
- 主体分镜区：6 格，3x2 网格，每格为电影画面。
- 每格下方独立信息栏：镜号、时长、景别、焦段、运镜、画面、动作、音频/台词/转场。
- 底部质量栏：Style｜Motion｜Negative。

中文文字政策：
- 故事板中的所有中文文字（栏目名、镜号、景别、运镜、信息标签）均强制后期合成。不要求模型原生生成任何中文。
- 不要在画面内放置成片字幕、对白气泡、正式片中文字。

六格要求，每格必须包含画面和动作：
1. {panel_01}
2. {panel_02}
3. {panel_03}
4. {panel_04}
5. {panel_05}
6. {panel_06}

质量要求：
high resolution, sharp details, clean layout, large readable panels, clear cinematic frames, professional storyboard, visual-readable storyboard, anchor-enhanced layout, explicit action moments, visible motion cues, readable dialogue strips, no cluttered text, no tiny unreadable labels, no complex legend, no excessive arrows, no watermark, no garbled text.

禁止加入剧本和资产表中没有的角色、道具、文字、徽章、武器或超自然元素。不要重新设计角色，不要重新设计场景，不要生成成片字幕，不要水印，不要 logo。
```
