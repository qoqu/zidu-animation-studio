---
name: zidu-animation-studio
description: 漫剧制作· AI动画生产· 动漫短剧工业化流程。涵盖立项评估（成本估算/模型审计/风格锚点锁定）、小说改编剧本、角色身份板、场景母图、故事板、Prompt 编译（含动作难度分级）、可生产性审查、Provider Gate、分阶段图像视频生成（试生成+批量反馈闭环）、资产版本管理、Review 审查、交付打包。当用户要求制作漫剧、做AI动画、开动画项目、跑漫剧流程、生产动画内容或启动动画项目时使用。支持从网文小说自动改编为漫剧剧本，含男女频节奏适配方案。项目原名 zidu-animation-studio（自渡动画工作室）。
---

# 自渡动画工作室 (Zidu Animation Studio)

Use this skill to run a controlled AI comic-drama production workflow. Keep all paid, external, upload, publish, image generation, and video generation actions blocked until the user explicitly approves them.

## Start

Read these files first:

- `AGENTS.md` for execution rules.
- `WORKFLOW.md` for staged production — contains the interaction contract (what to present, what user decides, what gets written, gate conditions).
- `QUICKSTART.md` for commands.

If the user provides a novel/text for adaptation, read `references/market-rules.md` first for market compliance, then `references/novel-adaptation-rules.md` for adaptation methodology before Stage 0.

### Core Stage -1 Gates (read before any production)

These are mandatory pre-production checks defined in WORKFLOW.md Stage -1:
1. **成本估算** — estimate generation costs, user confirms budget
2. **模型能力审计** — benchmark candidate models, select optimal one
3. **风格锚点定义与锁定** — user locks visual style via test shots, written to project_spec.style_anchor
4. **原有评估** — genre, platform, audience, risk checklist

All four must pass before entering Stage 0.

### 剧本生成子模块（独立运行）

If the user only needs script generation, not video production:

```powershell
python scripts\script_module.py --novel <path> --output <dir> --episodes 80
```

This sub-module will:
1. Analyze novel market and genre
2. Plan episode structure
3. Generate first episode template
4. Optional: run visual check

Output directory structure:
```
script_output/
├── analysis_report.md      # market analysis report
├── character_profiles.md   # character profiles
├── episode_plan.md         # episode plan
├── project_schedule.md     # project schedule
└── episodes/
    └── 第01集.md           # first episode script template
```

### 完整漫剧项目

Create a project with:

```powershell
python scripts\init_project.py --slug <slug> --title "<title>"
```

Validate with:

```powershell
python scripts\validate_project.py projects\<slug>
```

## Core Rules

- Do not invent characters, scenes, props, symbols, text, weapons, or effects outside `source/source.md` and `ctl/asset_manifest.json`.
- Use `PROJECT_TEMPLATE/` for new projects.
- Use `prompts/` templates only after reading project source and asset constraints.
- Run Prompt Gate before provider use.
- Run Provider Gate before generation.
- Register asset versions immediately after importing or generating assets.
- Only `approved` assets can enter downstream work.
- Treat `needs_user_review` as blocked until the user confirms.
- **Stage 7 分阶段生产**：先试生成（1镜）→ review → 批量（每批≤5镜）→ review，不跳过。
- **Stage -1 四项门禁**：成本估算、模型审计、风格锚点锁定、原有评估，缺一不可。
- **可生产性审查**：剧本完成后逐镜检查动作难度等级（✅/⚠️/❌），❌等级动作必须改剧本，不通过不进故事板。

## Resources

- `schemas/`: JSON schemas for project state, provider gate, reviews, storyboard, and assets.
- `scripts/`: local dry-run scripts for initialization, validation, asset registration, prompt checking, provider checking, and package manifests.
- `references/`: concise reusable production notes (script format standard, market rules, industrial gates, common pitfalls, frequency adaptation guide).
- `examples/demo_ep01/`: minimal working demo.
