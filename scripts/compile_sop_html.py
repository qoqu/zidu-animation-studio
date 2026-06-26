#!/usr/bin/env python3
"""
自渡动画工作室 — SOP 流水线 HTML 生成器

从 WORKFLOW.md 编译出可视化 HTML 页面。
支持热重载模式（--watch），修改 WORKFLOW.md 后浏览器自动刷新。

Usage:
  python scripts/compile_sop_html.py                  # 生成 sop_pipeline.html
  python scripts/compile_sop_html.py --serve          # 生成 + 启动 HTTP 服务
  python scripts/compile_sop_html.py --watch          # 生成 + 服务 + 监听文件变化 + 自动刷新
  python scripts/compile_sop_html.py --port 8080      # 指定端口
  python scripts/compile_sop_html.py --output custom.html  # 指定输出文件

依赖：Python 3.8+ | watchdog（可选，--watch 模式需要）
"""
from __future__ import annotations

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

import argparse
import hashlib
import html as htmlmod
import http.server
import json
import os
import pathlib
import re
import sys
import threading
import time
import webbrowser

# ──────────────────────────────────────────────────────────────
# 0. 路径常量
# ──────────────────────────────────────────────────────────────
ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW_PATH = ROOT / "WORKFLOW.md"
DEFAULT_OUTPUT = ROOT / "sop_pipeline.html"

# ──────────────────────────────────────────────────────────────
# 1. Stage 数据结构
# ──────────────────────────────────────────────────────────────
# 每个 stage 是一个 dict：
#   id        唯一标识     str
#   num       Stage 编号  str (如 "-1", "0", "3.5")
#   title     标题         str
#   subtitle  副标题       str
#   layer     颜色层       str (l1-l7)
#   detail    展开说明     str
#   steps     子步骤列表   list[dict] (title/desc/meta)
#   gates     门禁列表     list[dict] (name/type/desc)
#   scripts   关联脚本     list[str] (文件名)
#   output    输出文件     str
#   openDefault 默认展开  bool

STAGES: list[dict] = [
    # ─── 三层管线总图（特殊节点） ───
    dict(
        id="layer-overview",
        num="",
        title="三层管线总图",
        subtitle="小说 → 资产 → 生产",
        layer="l1",
        openDefault=True,
        detail="",
        steps=[],
        gates=[],
        scripts=["novel_to_source.py", "compile_asset_manifest.py",
                 "inherit_assets.py", "adapt_novel.py"],
        output="",
        bodyHtml=r"""
<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin:8px 0">
  <div class="layer-card" style="border-top:3px solid var(--accent)">
    <div class="lname">Layer 1: 剧情线</div>
    <code class="ltool">adapt_novel.py</code>
    <div class="ldesc">从小说提取冲突、爽点、钩子，输出分析报告给写剧本的人用。</div>
  </div>
  <div class="layer-card" style="border-top:3px solid var(--purple)">
    <div class="lname">Layer 2: 资产定义线</div>
    <code class="ltool">novel_to_source.py</code>
    <div class="ldesc">从小说提取角色外貌、场景陈设、道具描述，输出 source.md（资产词典）。</div>
  </div>
  <div class="layer-card" style="border-top:3px solid var(--green)">
    <div class="lname">Layer 3: 生产过滤线</div>
    <code class="ltool">compile_asset_manifest + inherit_assets</code>
    <div class="ldesc">剧本指定本集用什么资产 → 只生成本集实际出现的角色/场景/道具。</div>
  </div>
</div>
<div class="ldesc" style="margin-top:8px">
  <strong>为什么这样分：</strong>
  小说把 30 万字压缩到 30 秒剧本，角色外貌、场景细节第一个被砍。
  但如果资产直接从小说全部生成又浪费——角色去了二十个场景，这集只用一个祠堂。
  Layer 3 的过滤是必需的最后一道闸。
</div>
"""
    ),

    # ─── Stage 0 ───
    dict(
        id="stage-0",
        num="0",
        title="故事与剧本整理",
        subtitle="把故事变成可生产的 source.md",
        layer="l2",
        openDefault=True,
        detail="核心环节：从小说到剧本的全流程治理。0.0 预检 → 0.1a/0.1b/0.1c 并行 → 0.2 分集规划 → 0.3a 单集剧本 → 0.3b 资产挑选 → 0.4 视觉化 → 0.5 可生产性审查 → 0.6 最终输出。",
        steps=[
            dict(title="0.0 预检", desc="13 项检查：字数/章节/编码/频段/调性/**基底**/角色/冲突/爽点/钩子/视觉化/高张力/主技法（前10项阻塞）",
                 meta="scripts/check_stage0_readiness.py"),
            dict(title="0.1a 全文扫描（强制）", desc="扫完整小说 → 高潮段/冲突主线/节奏落点。手中有地图不迷路",
                 meta="adapt_novel.py --phase full-scan"),
            dict(title="0.1b 素材提取", desc="从高潮段选点：爽点/钩子/高张力片段。输出 analysis_report.md",
                 meta="adapt_novel.py --phase extract"),
            dict(title="0.1c 全量资产提取（与 0.1a/0.1b 并行）", desc="提取角色/场景/道具全量定义写到 source.md 资产节。不判断是否主线",
                 meta="novel_to_source.py"),
            dict(title="⛩️ 0.1→0.2 Gate", desc="素材充分性闭环：核心冲突≥2、爽点密度≥0.3×集数、钩子≥0.5×集数、高张力≥3",
                 meta="check_0_1_to_0_2.py"),
            dict(title="0.2 分集规划", desc="用提取的冲突/爽点/钩子重新编排故事曲线。不是按小说章节分集",
                 meta="gen_episode_plan.py"),
            dict(title="⛩️ 0.2→0.3 Gate（v4.0 三层校验）", desc="① FAIL 结构骨架（5硬门禁+beat标签）② WARN 视觉可拍性 ③ INFO 密度参考",
                 meta="check_0_2_to_0_3.py + beat_tags.py"),
            dict(title="0.3a 单集剧本写作", desc="不要打开小说一句句翻译。用 0.1 提取的素材重构剧本。读 episode_plan.md 三幕分镜 + design.json 资产",
                 meta="design_episode.py + write_episode_from_design.py"),
            dict(title="0.3b per-episode 资产挑选", desc="从 source.md 全集 grep 该集用到的 asset_id 写入该集 manifest。不是新生成",
                 meta="compile_asset_manifest.py --episode N"),
            dict(title="⛩️ 0.3→0.4 Gate", desc="❌动作已改写 + <3 个 ✗ 才通过；连续 2 次不通过人工介入",
                 meta="write_episode.py --check-plan"),
            dict(title="0.4 视觉化检查", desc="13 维校验：代词/场景/钩子/结构/付费集/logline/调性/空镜率等",
                 meta="check_visual.py → 评分≥80 通过"),
            dict(title="0.5 可生产性审查", desc="逐镜审查：角色≤2/无❌/⚠️有拆解/物理规避/商业价值保留",
                 meta="check_producibility.py"),
            dict(title="0.6 最终输出", desc="整合为 source/source.md", meta="全部 PASS → 进 Stage 1"),
        ],
        gates=[
            dict(name="📜 素材就绪", type="block", desc="13 项预检全部通过（前10阻塞+后3警告）→ 解锁 0.1"),
            dict(name="⛩️ 0.1→0.2", type="block", desc="核心冲突/角色/频段/调性 ✓ 才通过"),
            dict(name="⛩️ 0.2→0.3 (v4.0)", type="block", desc="第一层 5 条硬门禁+beat 标签 ✓ 才通过"),
            dict(name="⛩️ 0.3→0.4", type="block", desc="❌动作已改写 + <3 个 ✗ 才通过"),
            dict(name="🎨 视觉化≥80", type="block", desc="评分 ≥80 或用户明确豁免"),
            dict(name="🏭 可生产性", type="block", desc="全部 PASS → 进 Stage 1"),
        ],
        scripts=["check_stage0_readiness.py", "adapt_novel.py", "novel_to_source.py",
                 "check_0_1_to_0_2.py", "gen_episode_plan.py", "write_episode.py",
                 "design_episode.py", "write_episode_from_design.py", "check_0_2_to_0_3.py",
                 "beat_tags.py", "check_visual.py", "check_producibility.py",
                 "stage0_rules.py"],
        output="source/ (source.md · analysis_report.md · character_profiles.md · "
               "episode_plan.md · design.json · script files · 7 份 _check_*.json 报告)",
    ),

    # ─── Stage 1 ───
    dict(
        id="stage-1",
        num="1",
        title="项目初始化 + 初评",
        subtitle="建立项目骨架，完成成本/模型/风格/市场/风险初评",
        layer="l3",
        detail="一键创建项目骨架。原 Stage -1 立项评估已合并到本 Stage（v4.0.19）。"
               "项目都开始改编了不存在\"要不要做\"的问题——初评是帮定位的雷达，不是卡流程的闸。"
               "初评项不阻塞生产，评估结论写入 project_spec 供 Stage 12 数据复盘回照。",
        steps=[
            dict(title="1.A 项目初始化", desc="运行 init_project.py 创建目录/状态/Gate 文件",
                 meta="写入: source.md + project_spec + pipeline_state + provider_gate"),
            dict(title="1.B 成本估算（初评）", desc="按总镜头数和单次生成成本算总预算，给出预算红线",
                 meta="写入: project_spec.budget · 初评项不阻塞生产"),
            dict(title="1.C 模型能力审计（初评）", desc="同 prompt 出 3-5 张 test shot，对比风格吻合度/成本",
                 meta="写入: project_spec.model_selection · 花钱的项可延后到出图前"),
            dict(title="1.D 角色一致性路线（初评）", desc="i2i（图生图/主力） vs prompt_based（纯文生图/备用）",
                 meta="写入: project_spec.character_consistency_path"),
            dict(title="1.E 风格锚点锁定（初评）", desc="出 2-3 张风格 test shot，锁定后不可单独变更。v4.0.31：基底选择已前移至 Stage 0.0，本项只做 test shot 验证 + 风格锚点最终 lock",
                 meta="写入: project_spec.style_anchor · 花钱的项可延后到出图前"),
            dict(title="1.F 市场竞争力评估（初评）", desc="赛道竞争热度分析、人群匹配度、差异化空间、爆款潜力预估",
                 meta="写入: project_spec.market_position · 初评项不阻塞生产"),
            dict(title="1.G 原有评估（初评）", desc="题材合规结论、平台适配分析、目标受众画像、风险清单",
                 meta="写入: project_spec.status + risks · 初评项不阻塞生产"),
            dict(title="1.H 美术基底二次自检（v4.0.31 新增）", desc="引用 Stage 0.0 已锁定的 style_baseline 字段做二次校验，默认通过。跨 Stage 切基底 = 警告",
                 meta="scripts/stage0_rules.py:style_baseline_gate_check · 不阻塞生产"),
        ],
        gates=[
            dict(name="📁 结构验证", type="block", desc="文件结构创建成功，validate_project.py 通过"),
            dict(name="📋 初评完成", type="warn", desc="六项初评数据写入 project_spec（不阻塞生产）"),
        ],
        scripts=["init_project.py", "validate_project.py"],
        output="source/source.md · ctl/project_spec.json（含初评数据）· ctl/pipeline_state.json · ctl/provider_gate.json",
    ),

    # ─── Stage 2 ───
    dict(
        id="stage-2",
        num="2",
        title="资产清单",
        subtitle="把故事需求整理成资产需求",
        layer="l3",
        detail="资产类型: character / scene / prop / storyboard / image / video / prompt。从剧本提取角色、场景、道具列表。",
        steps=[],
        gates=[
            dict(name="📋 资产确认", type="block", desc="资产清单确认后才能在后续阶段生成资产"),
        ],
        scripts=["compile_asset_manifest.py", "validate_json.py"],
        output="ctl/asset_manifest.json",
    ),

    # ─── Stage 3 ───
    dict(
        id="stage-3",
        num="3",
        title="角色母图 / 身份板 Gate",
        subtitle="建立角色一致性资产",
        layer="l4",
        detail="16:9，含多视角、多姿势、表情研究。核心操作：多模型版本抽卡固定角色。"
               "同一 prompt 在不同模型版本下出图效果差异很大——先抽到最像脸型，再锁版出多角度三视图。",
        steps=[],
        gates=[
            dict(name="👤 角色通过", type="block",
                 desc="所有角色至少有 1 个 approved 版本才进入故事板"),
        ],
        scripts=["image_provider.py", "stage3_trial.py"],
        output="assets/characters/ · asset version 记录 · selected_model_version",
    ),

    # ─── Stage 3.5 ───
    dict(
        id="stage-35",
        num="3.5",
        title="场景母图 / 关键视觉 Gate",
        subtitle="建立可复用的场景空间基准",
        layer="l4",
        detail="16:9，含近中远景空间层。逐场景出母图。",
        steps=[],
        gates=[
            dict(name="🏞️ 场景通过", type="block",
                 desc="每个场景至少有 1 个 approved 母图才能进入故事板绑定表"),
        ],
        scripts=["image_provider.py"],
        output="assets/scenes/ · asset version 记录",
    ),

    # ─── Stage 4 ───
    dict(
        id="stage-4",
        num="4",
        title="故事板 Gate",
        subtitle="把剧情转为镜头计划板",
        layer="l4",
        detail="每格含镜号/时长/景别/运镜/角色动作/场景/光色/情绪/音频。逐格绑定 approved 角色/场景/道具资产。",
        steps=[],
        gates=[
            dict(name="🎬 故事板通过", type="block",
                 desc="ref_bound_storyboard → 才能进入首帧/视频阶段"),
        ],
        scripts=["compile_storyboard.py"],
        output="assets/storyboard/ · asset version 记录 · reference_images_used 标记",
    ),

    # ─── Stage 5 ───
    dict(
        id="stage-5",
        num="5",
        title="Prompt 编译",
        subtitle="约束/剧本/资产/故事板 → 可生成 prompt",
        layer="l5",
        detail="视频 prompt 默认 ≤100 字，每镜标景别字段（远景/全景/中景/近景/特写）。"
               "格式：{景别} / {角色}在{场景}{动作}，镜头{运镜}，情绪{情绪}，光线{光线}，"
               "保持参考图一致，16:9，漫剧质感。",
        steps=[],
        gates=[
            dict(name="📝 Prompt 门禁", type="block",
                 desc="prompt_gate_check.py 通过 + 动作难度复查 + 景别字段完整"),
        ],
        scripts=["compile_character_prompts.py", "compile_scene_prompts.py",
                 "compile_prop_prompts.py", "compile_storyboard.py",
                 "compile_shot_prompts.py", "compile_common.py", "prompt_gate_check.py"],
        output="prompts/formal_prompts/*.md · prompts/video_prompts/*.md",
    ),

    # ─── Stage 6 ───
    dict(
        id="stage-6",
        num="6",
        title="Provider Gate",
        subtitle="确认外部生成通道可用",
        layer="l5",
        detail="运行 provider smoke test 确认 API 通道可用。",
        steps=[],
        gates=[
            dict(name="🔌 Provider 门禁", type="block",
                 desc="production_allowed && approved_by_user && smoke_test_passed"),
        ],
        scripts=["provider_gate_check.py", "unlock_provider_gate.py"],
        output="ctl/provider_gate.json",
    ),

    # ─── Stage 7 ───
    dict(
        id="stage-7",
        num="7",
        title="图像/视频生成",
        subtitle="执行已审批的生成任务",
        layer="l5",
        detail="区分镜头类型：环绕/特写（仅需首帧）、场景切换（首帧+尾帧双约束）、"
               "两图拼接（人物出场/神兽飞出）。",
        steps=[
            dict(title="7.1 试生成阶段", desc="首镜/首张先出 1 个样本。通过后才允许批量",
                 meta="stage7_trial.py / stage7_trial_character.py"),
            dict(title="7.2 批量生成阶段", desc="每批 ≤5 镜，逐批展示。不可混用不同生成策略",
                 meta="stage7_batch_run.py + stage7_breaker.py"),
        ],
        gates=[
            dict(name="🔬 试生成门禁", type="block", desc="首镜试生成 review 通过 → 才允许批量"),
            dict(name="📦 批量门禁", type="block", desc="当前批次出现 ≥1 镜 rejected → 暂停批量"),
            dict(name="🎥 视频门禁", type="check", desc="连续 3 失败熔断；首选 wan2.6-i2v"),
        ],
        scripts=["image_provider.py", "video_provider.py", "stage7_trial.py",
                 "stage7_trial_character.py", "stage7_batch_run.py", "stage7_breaker.py",
                 "stage8_video_batch.py"],
        output="output/trial/ · output/ · asset version · 镜头生成策略标记",
    ),

    # ─── Stage 8 ───
    dict(
        id="stage-8",
        num="8",
        title="Review / Asset Version Gate",
        subtitle="决定资产是否能进入下游",
        layer="l6",
        detail="列出所有 needs_user_review 的资产，逐项设置状态：approved / rejected / deprecated。"
               "只有 approved 可以进入下游。",
        steps=[],
        gates=[
            dict(name="✅ 最终审批", type="block", desc="只有 approved 进入下游"),
        ],
        scripts=["review_dashboard.py", "asset_version_register.py"],
        output="asset_manifest.json · asset version 状态",
    ),

    # ─── Stage 9 ───
    dict(
        id="stage-9",
        num="9",
        title="交付打包",
        subtitle="输出可检查、可交接的项目包",
        layer="l6",
        detail="运行 package_project.py 输出缺失项报告。",
        steps=[],
        gates=[
            dict(name="📦 打包门禁", type="block", desc="项目文件清单无缺失项"),
        ],
        scripts=["stage9_video_concat.py", "quality_check.py", "verify_project_closure.py"],
        output="output/package_manifest.json · 缺失项报告",
    ),

    # ─── Stage 10 ───
    dict(
        id="stage-10",
        num="10",
        title="后期剪辑",
        subtitle="零散镜头拼接成可发布的成品",
        layer="l7",
        detail="4 个阶段：筛选粗剪 → 精剪转场 → 配乐音效 → 终版导出。"
               "所有中文题字、字幕、印章、UI 文字全部后期合成，不在生成阶段依赖模型输出。",
        steps=[
            dict(title="10.1 筛选与粗剪", desc="排除有瑕疵镜头，同场景同动作保留最好版本",
                 meta="→ edit_cutlist.json"),
            dict(title="10.2 精剪（转场与节奏）", desc="闪黑转场（场景切换）/ 叠化转场（卡顿柔化）/ 硬切（动作连贯）",
                 meta="→ 每对镜头有明确转场方案"),
            dict(title="10.3 配乐与音效", desc="根据故事风格推荐 BGM 方向",
                 meta="→ BGM 选型写入剪辑清单"),
            dict(title="10.4 终版导出", desc="9:16 竖屏、1080p、30fps、H.264 等平台兼容格式",
                 meta="→ final.mp4 + srt 字幕"),
        ],
        gates=[
            dict(name="🎞️ 剪辑完成", type="block", desc="导出文件可播放、无错帧、音频同步"),
        ],
        scripts=["stage9_video_concat.py", "stage10_subtitle_burn.py"],
        output="assets/output/（粗剪/精剪/配乐/终版）· edit_cutlist.json · final.mp4 · .srt",
    ),

    # ─── Stage 11 ───
    dict(
        id="stage-11",
        num="11",
        title="Phase 3 治理层",
        subtitle="手动作业打包成可重复端到端流程",
        layer="l7",
        detail="把 Stage 0-10 的手动作业打包成可验证的端到端流程。跨集继承、一键跑全链、错误熔断。",
        steps=[
            dict(title="11.1 跨集资产继承", desc="从已有项目复制 + 调整 spec。角色/场景 inherit 到新项目",
                 meta="spec_generator.py --from --inherit"),
            dict(title="11.2 一键跑全链（10步）", desc="validate→inherit→manifest→compile prompt→gate→"
                 "unlock→gen image→gen video→revalidate→report",
                 meta="orchestrator.py [--only-steps] [--dry-run]"),
            dict(title="11.3 错误熔断+降级", desc="默认 stop on first failure。连续失败走备选路径："
                 "GBK 编码→RMB 替换；i2i 不可用→B 计划 prompt 注入；出图失败→--no-generate 跳过",
                 meta="内置 orchestrator"),
        ],
        gates=[],
        scripts=["orchestrator.py", "spec_generator.py", "inherit_assets.py",
                 "video_provider.py", "stage8_video_batch.py"],
        output="pipeline_state.json · spec.json · 跨集资产复制",
    ),
    # ─── Stage 12 ───
    dict(
        id="stage-12",
        num="12",
        title="数据复盘",
        subtitle="发布后真实数据回照初评，迭代评估模型",
        layer="l7",
        detail="项目发布后拿真实市场反馈（播放量/完播率/互动数据/用户反馈）"
               "回照 Stage 1 六项初评，逐项对照偏差，输出校准结论。"
               "复盘是改进工具不是审批环节。校准结论累计跨项目迭代——"
               "第一个项目的复盘影响第二个项目的初评模型，形成闭环。",
        steps=[
            dict(title="12.1 数据收集", desc="汇总发布平台数据：播放量、完播率、点赞/收藏/转发、评论区关键词、用户画像",
                 meta="写入: output/analytics_raw.json"),
            dict(title="12.2 逐项对照", desc="Stage 1 六项初评 vs 真实结果：成本/模型/路线/风格/市场/风险逐一对比偏差",
                 meta="6项对照表"),
            dict(title="12.3 校准结论", desc="哪些维度权重需调整、哪些评估方法需改进、哪些阈值需修正",
                 meta="写入: ctl/retrospective.json"),
        ],
        gates=[
            dict(name="🔄 闭环", type="info", desc="无阻塞门禁。复盘是改进工具不是审批环节"),
        ],
        scripts=[],
        output="ctl/retrospective.json（逐项偏差 + 校准建议 + 评估模型版本号）",
    ),

]

# ──────────────────────────────────────────────────────────────
# 2. 脚本清单
# ──────────────────────────────────────────────────────────────
SCRIPTS: list[dict] = [
    dict(name="adapt_novel.py",        desc="小说素材提取 — 0.1a 全文扫描 + 0.1b 素材提取"),
    dict(name="beat_tags.py",           desc="beat 标签体系 v4.0 — 四组标签 + 五条硬门禁校验"),
    dict(name="check_0_1_to_0_2.py",   desc="Stage 0.1→0.2 反馈门禁 — 素材充分性闭环"),
    dict(name="check_0_2_to_0_3.py",   desc="Stage 0.2→0.3 三层校验门禁 — beat+视觉+密度"),
    dict(name="check_episode.py",       desc="单集剧本质量校验"),
    dict(name="check_producibility.py", desc="可生产性审查 — 逐镜 PASS/FAIL"),
    dict(name="check_stage0_readiness.py", desc="Stage 0.0 预检 — 12 项检查"),
    dict(name="check_visual.py",        desc="视觉化检查 — 13 维评分"),
    dict(name="common.py",              desc="公共模块（GBK 治本 setup_utf8_stdout 等）"),
    dict(name="compile_asset_manifest.py", desc="资产清单编译 — 从 source.md 抽资产"),
    dict(name="compile_character_prompts.py", desc="角色 prompt 编译"),
    dict(name="compile_common.py",      desc="编译公共模块（get_character_brief 等）"),
    dict(name="compile_prop_prompts.py", desc="道具 prompt 编译"),
    dict(name="compile_scene_prompts.py", desc="场景 prompt 编译"),
    dict(name="compile_shot_prompts.py", desc="镜头 prompt 编译"),
    dict(name="compile_storyboard.py",  desc="故事板编译"),
    dict(name="design_episode.py",      desc="单集设计（design.json 生成）"),
    dict(name="image_provider.py",      desc="图像 Provider 封装（DashScope qwen-image）"),
    dict(name="inherit_assets.py",      desc="跨集资产继承 — 复制角色/场景资产到新项目"),
    dict(name="init_project.py",        desc="项目初始化 — 建目录/状态/Gate 文件"),
    dict(name="novel_to_source.py",     desc="小说→资产定义桥梁 — 提取角色/场景/道具到 source.md"),
    dict(name="orchestrator.py",        desc="一键跑全链 — 10 步治理执行器"),
    dict(name="plan_episodes.py",       desc="分集规划模块"),
    dict(name="prompt_gate_check.py",   desc="Prompt 合法性检查"),
    dict(name="provider_gate_check.py", desc="Provider Gate 检查"),
    dict(name="quality_check.py",       desc="质检（SSIM/黑屏/超时长等）"),
    dict(name="review_dashboard.py",    desc="Review 面板 — 列出所有 needs_user_review 资产"),
    dict(name="stage0_rules.py",        desc="Stage 0 规则集中声明 — 阈值/等级/阶段启用"),
    dict(name="stage7_batch_run.py",    desc="批量图像生成"),
    dict(name="stage7_breaker.py",      desc="生成拆解器（❌→改写 / ⚠️→拆解）"),
    dict(name="stage7_trial.py",        desc="试生成（首镜验证）"),
    dict(name="stage7_trial_character.py", desc="角色试生成"),
    dict(name="stage8_video_batch.py",  desc="批量视频生成 — wan2.6/2.7 双方案"),
    dict(name="stage9_video_concat.py", desc="视频拼接 — FFmpeg concat demuxer"),
    dict(name="stage10_subtitle_burn.py", desc="字幕烧入 — srt/ass + mp4 多版输出"),
    dict(name="spec_generator.py",      desc="Spec 生成器 — 从已有项目复制+调整"),
    dict(name="unlock_provider_gate.py", desc="解锁 Provider Gate"),
    dict(name="validate_json.py",       desc="JSON schema 校验"),
    dict(name="validate_project.py",    desc="项目结构 + spec schema 验证"),
    dict(name="verify_project_closure.py", desc="项目闭环验证"),
    dict(name="video_provider.py",      desc="视频 Provider（wan2.6-i2v / wan2.7-i2v）"),
    dict(name="write_episode.py",       desc="剧本写入"),
    dict(name="write_episode_from_design.py", desc="从 design.json 写剧本"),
]

# ──────────────────────────────────────────────────────────────
# 3. 参考文档
# ──────────────────────────────────────────────────────────────
REFERENCES: list[dict] = [
    dict(name="novel-adaptation-rules.md",    desc="小说改编规则 — 前5秒爆点/开篇强冲突/对话式规范"),
    dict(name="frequency-adaptation-guide.md", desc="频段改编指南 — 女频/男频/混频技法分配"),
    dict(name="script-format-standard.md",    desc="剧本格式规范 — 含 v4.0 beat 标签体系 §10.5"),
    dict(name="paywall-integration.md",       desc="付费墙集成参考"),
    dict(name="STATE_MACHINE.md",             desc="工作流状态机 — 4 状态 + 转换规则 + 失败重试"),
    dict(name="wan26-2-7-i2v-params.md",     desc="视频生成参数 — wan2.6/2.7 双方案 + 9 失败路径"),
]

# ──────────────────────────────────────────────────────────────
# 4. HTML 生成
# ──────────────────────────────────────────────────────────────

def esc(s: str) -> str:
    """HTML 转义"""
    return htmlmod.escape(s, quote=True)

def stage_to_json(stages: list[dict]) -> str:
    """仅序列化前端需要的字段"""
    clean = []
    for s in stages:
        item = {
            "id": s["id"],
            "num": s["num"],
            "title": s["title"],
            "subtitle": s["subtitle"],
            "layer": s["layer"],
            "openDefault": s.get("openDefault", False),
            "detail": s.get("detail", ""),
            "steps": s.get("steps", []),
            "gates": s.get("gates", []),
            "scripts": s.get("scripts", []),
            "output": s.get("output", ""),
            "bodyHtml": s.get("bodyHtml", ""),
        }
        clean.append(item)
    return json.dumps(clean, ensure_ascii=False, indent=2)

def generate_html(stages: list[dict]) -> str:
    """
    生成完整的 HTML 页面。
    """
    stages_json = stage_to_json(stages)
    scripts_json = json.dumps(SCRIPTS, ensure_ascii=False, indent=2)
    refs_json = json.dumps(REFERENCES, ensure_ascii=False, indent=2)
    stage_count = len([s for s in stages if s["id"] != "layer-overview"])
    script_count = len(SCRIPTS)
    gate_count = sum(len(s.get("gates", [])) for s in stages)
    ref_count = len(REFERENCES)

    now_str = time.strftime("%Y-%m-%d %H:%M")

    # 避免与 JS 模板冲突
    html_content = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>自渡动画工作室 SOP 流水线</title>
<style>
*,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
:root{{
  --bg:#0f1117;--bg2:#161822;--bg3:#1c1f2e;--bg4:#252840;
  --text:#e2e4ef;--text2:#9ea1b5;--text3:#6b6f85;
  --accent:#6c8eff;--accent2:#4a6bd6;--accent-glow:rgba(108,142,255,.25);
  --green:#34d399;--green-bg:rgba(52,211,153,.12);
  --red:#f87171;--red-bg:rgba(248,113,113,.12);
  --orange:#fbbf24;--orange-bg:rgba(251,191,36,.12);
  --purple:#a78bfa;--purple-bg:rgba(167,139,250,.12);
  --cyan:#22d3ee;--cyan-bg:rgba(34,211,238,.12);
  --pink:#f472b6;--pink-bg:rgba(244,114,182,.12);
  --radius:10px;--radius-sm:6px;
  --font:'SF Pro','Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;
  --mono:'Cascadia Code','Fira Code','JetBrains Mono','Consolas',monospace;
}}
html{{font-size:14px}}
body{{font-family:var(--font);background:var(--bg);color:var(--text);line-height:1.6;min-height:100vh}}
.app{{max-width:1280px;margin:0 auto;padding:20px}}
header{{text-align:center;padding:32px 20px 24px;border-bottom:1px solid var(--bg3);margin-bottom:28px}}
header h1{{font-size:1.8rem;font-weight:700;letter-spacing:-.5px;background:linear-gradient(135deg,var(--accent),var(--purple));-webkit-background-clip:text;-webkit-text-fill-color:transparent}}
header .subtitle{{color:var(--text2);margin-top:4px;font-size:.9rem}}
header .meta{{color:var(--text3);font-size:.8rem;margin-top:6px}}
header .meta span{{display:inline-block;margin:0 8px}}
.controls{{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:24px;padding:12px 16px;background:var(--bg2);border-radius:var(--radius);border:1px solid var(--bg3)}}
.controls input{{flex:1;min-width:160px;padding:8px 14px;border-radius:var(--radius-sm);border:1px solid var(--bg3);background:var(--bg3);color:var(--text);font-family:var(--font);font-size:.85rem;outline:none;transition:border-color .2s}}
.controls input:focus{{border-color:var(--accent)}}
.controls input::placeholder{{color:var(--text3)}}
.controls .badge{{display:inline-flex;align-items:center;gap:4px;padding:4px 10px;border-radius:20px;background:var(--bg3);color:var(--text2);font-size:.75rem;white-space:nowrap}}
.controls .badge.active{{background:var(--accent-glow);color:var(--accent)}}
.controls .badge.warn{{background:var(--orange-bg);color:var(--orange)}}
.controls .badge.green{{background:var(--green-bg);color:var(--green)}}
.overview-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:28px}}
.overview-card{{background:var(--bg2);border:1px solid var(--bg3);border-radius:var(--radius);padding:14px 16px;text-align:center;transition:border-color .2s}}
.overview-card:hover{{border-color:var(--bg4)}}
.overview-card .num{{font-size:1.6rem;font-weight:700;letter-spacing:-.3px}}
.overview-card .num.green{{color:var(--green)}}
.overview-card .num.accent{{color:var(--accent)}}
.overview-card .num.purple{{color:var(--purple)}}
.overview-card .num.cyan{{color:var(--cyan)}}
.overview-card .num.orange{{color:var(--orange)}}
.overview-card .label{{font-size:.75rem;color:var(--text3);margin-top:2px}}
.layer-section{{background:var(--bg2);border:1px solid var(--bg3);border-radius:var(--radius);padding:20px;margin-bottom:28px}}
.layer-section h2{{font-size:1.1rem;margin-bottom:14px;color:var(--text)}}
.layer-flow{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px}}
.layer-card{{background:var(--bg3);border-radius:var(--radius-sm);padding:14px}}
.layer-card .lname{{font-weight:600;font-size:.85rem;margin-bottom:6px}}
.layer-card .ltool{{font-size:.75rem;background:var(--bg4);display:inline-block;padding:1px 6px;border-radius:3px;font-family:var(--mono)}}
.layer-card .ldesc{{font-size:.78rem;color:var(--text2);margin-top:4px;line-height:1.5}}
.pipeline{{position:relative}}
.pipeline::before{{content:'';position:absolute;left:24px;top:0;bottom:0;width:2px;background:var(--bg4);z-index:0}}
.stage{{position:relative;margin-bottom:12px;z-index:1;background:var(--bg2);border:1px solid var(--bg3);border-radius:var(--radius);overflow:hidden;transition:border-color .2s,box-shadow .2s}}
.stage:hover{{border-color:var(--bg4)}}
.stage.search-hidden{{display:none}}
.stage-header{{display:flex;align-items:center;gap:12px;padding:14px 16px 14px 48px;cursor:pointer;user-select:none;position:relative}}
.stage-dot{{position:absolute;left:16px;top:50%;transform:translateY(-50%);width:16px;height:16px;border-radius:50%;border:2px solid var(--bg4);background:var(--bg2);transition:all .2s}}
.stage-dot.l1{{border-color:var(--accent);background:var(--accent-glow)}}
.stage-dot.l2{{border-color:var(--purple);background:var(--purple-bg)}}
.stage-dot.l3{{border-color:var(--green);background:var(--green-bg)}}
.stage-dot.l4{{border-color:var(--cyan);background:var(--cyan-bg)}}
.stage-dot.l5{{border-color:var(--orange);background:var(--orange-bg)}}
.stage-dot.l6{{border-color:var(--pink);background:var(--pink-bg)}}
.stage-dot.l7{{border-color:var(--red);background:var(--red-bg)}}
.stage-title{{font-size:.85rem;font-weight:600;flex:1}}
.stage-sub{{font-size:.72rem;color:var(--text3);margin-left:auto}}
.stage-toggle{{font-size:.75rem;color:var(--text3);transition:transform .2s;margin-left:8px;flex-shrink:0}}
.stage.open .stage-toggle{{transform:rotate(180deg)}}
.gate-tags{{display:flex;gap:4px;margin-left:8px;flex-shrink:0;flex-wrap:wrap}}
.gate-tag{{display:inline-flex;align-items:center;gap:3px;padding:2px 8px;border-radius:10px;font-size:.65rem;font-weight:500}}
.gate-tag.gate-block{{background:var(--red-bg);color:var(--red)}}
.gate-tag.gate-warn{{background:var(--orange-bg);color:var(--orange)}}
.gate-tag.gate-info{{background:var(--cyan-bg);color:var(--cyan)}}
.gate-tag.gate-check{{background:var(--purple-bg);color:var(--purple)}}
.stage-body{{display:none;padding:0 16px 16px 48px;border-top:1px solid var(--bg3)}}
.stage.open .stage-body{{display:block}}
.stage-detail{{font-size:.78rem;color:var(--text2);line-height:1.6;margin:10px 0}}
.stage-detail p{{margin-bottom:6px}}
.stage-detail strong{{color:var(--text)}}
.stage-step{{background:var(--bg3);border-radius:var(--radius-sm);padding:10px 12px;margin:6px 0}}
.stage-step h4{{font-size:.8rem;margin-bottom:4px;color:var(--text)}}
.stage-step .sdesc{{font-size:.75rem;color:var(--text2)}}
.stage-step .smeta{{font-size:.7rem;color:var(--text3);margin-top:2px;font-family:var(--mono)}}
.stage-scripts{{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0}}
.stage-scripts a{{font-family:var(--mono);font-size:.7rem;padding:2px 8px;border-radius:4px;background:var(--bg3);color:var(--cyan);border:1px solid var(--bg4);transition:background .2s;cursor:pointer;text-decoration:none}}
.stage-scripts a:hover{{background:var(--bg4)}}
.stage-gates{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:6px;margin:8px 0}}
.gate-item{{background:var(--bg3);border-radius:var(--radius-sm);padding:8px 10px;border-left:3px solid var(--bg4);font-size:.73rem}}
.gate-item.gi-block{{border-color:var(--red)}}
.gate-item.gi-warn{{border-color:var(--orange)}}
.gate-item.gi-info{{border-color:var(--cyan)}}
.gate-item.gi-check{{border-color:var(--accent)}}
.gate-item .gname{{font-weight:500;color:var(--text)}}
.gate-item .gdesc{{color:var(--text2);margin-top:2px;font-size:.7rem}}
.stage-output{{font-size:.72rem;color:var(--text3);margin-top:6px;padding:6px 10px;background:var(--bg3);border-radius:var(--radius-sm)}}
.stage-output strong{{color:var(--text2)}}
.version-footer{{margin-top:24px;padding:14px 20px;background:var(--bg2);border-radius:var(--radius);border:1px solid var(--bg3);font-size:.78rem;color:var(--text3);text-align:center}}
.livereload-banner{{background:var(--green-bg);color:var(--green);text-align:center;padding:6px 16px;border-radius:var(--radius-sm);font-size:.75rem;margin-bottom:16px;display:none}}
.livereload-banner.visible{{display:block}}
@media(max-width:800px){{.layer-flow{{grid-template-columns:1fr}}.stage-header{{flex-wrap:wrap;padding-left:40px}}.stage-dot{{left:12px;width:14px;height:14px}}.stage-body{{padding-left:40px}}.stage-sub{{width:100%;margin-left:0}}.stage-title{{font-size:.82rem}}.controls{{flex-direction:column}}.controls input{{width:100%}}header h1{{font-size:1.3rem}}.gate-tags{{margin-left:0}}.overview-grid{{grid-template-columns:repeat(2,1fr)}}}}
</style>
</head>
<body>
<div class="app">

<header>
  <h1>自渡动画工作室 SOP 流水线</h1>
  <div class="subtitle">端到端短剧/漫剧生产管线 — 交互合约版 v1.0</div>
  <div class="meta">
    <span>📦 {stage_count} 个 Stage</span>
    <span>🔧 {script_count} 个脚本</span>
    <span>🚪 {gate_count} 道门禁</span>
    <span>📄 {ref_count} 份参考文档</span>
    <span>🔄 <span id="meta-date">{now_str}</span></span>
  </div>
</header>

<div id="livereload-banner" class="livereload-banner">🔄 实时更新已启用 — 修改 WORKFLOW.md 后页面自动刷新</div>

<div class="overview-grid">
  <div class="overview-card"><div class="num green">{stage_count}</div><div class="label">管线阶段</div></div>
  <div class="overview-card"><div class="num accent">{script_count}</div><div class="label">可执行脚本</div></div>
  <div class="overview-card"><div class="num purple">{gate_count}</div><div class="label">门禁检查项</div></div>
  <div class="overview-card"><div class="num cyan">{ref_count}</div><div class="label">参考文档</div></div>
</div>

<div class="controls">
  <input type="text" id="search-input" placeholder="搜索 Stage / 脚本 / 门禁..." />
  <span class="badge" id="result-count">{stage_count} 个</span>
  <span class="badge active">📋 v4.0.0</span>
  <span class="badge green">🟢 编译: {now_str}</span>
</div>

<div class="pipeline" id="pipeline"></div>

<div class="version-footer">
  <div style="margin-bottom:4px"><strong>自渡动画工作室 SOP</strong> — WORKFLOW.md 驱动</div>
  <div style="font-size:.72rem">
    由 <code style="font-family:var(--mono);background:var(--bg3);padding:1px 4px;border-radius:3px">scripts/compile_sop_html.py</code> 自动生成 ·
    <code style="font-family:var(--mono);background:var(--bg3);padding:1px 4px;border-radius:3px">--watch</code> 模式支持热重载 ·
    <a href="#" onclick="document.getElementById('search-input').value='';document.getElementById('search-input').dispatchEvent(new Event('input'));return false">清空搜索</a>
  </div>
</div>

</div>

<script>
// ═══════════ DATA (auto-generated by compile_sop_html.py) ═══════════
const STAGES = {stages_json};
const SCRIPTS = {scripts_json};
const REFERENCES = {refs_json};

// ═══════════ RENDER ═══════════
function getLayerColor(l){{const m={{l1:'var(--accent)',l2:'var(--purple)',l3:'var(--green)',l4:'var(--cyan)',l5:'var(--orange)',l6:'var(--pink)',l7:'var(--red)'}};return m[l]||'var(--text3)'}}

const pipeline = document.getElementById('pipeline');
const searchInput = document.getElementById('search-input');
const resultCount = document.getElementById('result-count');

STAGES.forEach((stage, idx) => {{
  const el = document.createElement('div');
  el.className = 'stage';
  el.dataset.stageId = stage.id;
  el.dataset.searchText = [stage.num, stage.title, stage.subtitle, ...(stage.scripts||[]), ...(stage.gates||[]).map(g=>g.name)].join(' ').toLowerCase();

  const dot = document.createElement('div');
  dot.className = `stage-dot ${{stage.layer}}`;
  el.appendChild(dot);

  const header = document.createElement('div');
  header.className = 'stage-header';
  header.onclick = () => el.classList.toggle('open');

  const titleSpan = document.createElement('span');
  titleSpan.className = 'stage-title';
  titleSpan.textContent = stage.num ? `Stage ${{stage.num}}：${{stage.title}}` : stage.title;
  header.appendChild(titleSpan);

  // Gate tags
  if (stage.gates && stage.gates.length > 0) {{
    const tags = document.createElement('div');
    tags.className = 'gate-tags';
    const counts = {{block:0,warn:0,info:0,check:0}};
    stage.gates.forEach(g => {{ if (counts[g.type]!==undefined) counts[g.type]++; }});
    if (counts.block) {{ const t=document.createElement('span'); t.className='gate-tag gate-block'; t.textContent=`⛔ ${{counts.block}}`; tags.appendChild(t); }}
    if (counts.warn)  {{ const t=document.createElement('span'); t.className='gate-tag gate-warn';  t.textContent=`⚠️ ${{counts.warn}}`;  tags.appendChild(t); }}
    if (counts.check) {{ const t=document.createElement('span'); t.className='gate-tag gate-check'; t.textContent=`🔍 ${{counts.check}}`; tags.appendChild(t); }}
    header.appendChild(tags);
  }}

  const sub = document.createElement('span');
  sub.className = 'stage-sub';
  sub.textContent = stage.subtitle;
  header.appendChild(sub);

  const toggle = document.createElement('span');
  toggle.className = 'stage-toggle';
  toggle.textContent = '▼';
  header.appendChild(toggle);
  el.appendChild(header);

  // Body
  const body = document.createElement('div');
  body.className = 'stage-body';

  // Custom bodyHtml (for layer-overview)
  if (stage.bodyHtml) {{
    body.innerHTML = stage.bodyHtml;
    // Append scripts after bodyHtml
    if (stage.scripts && stage.scripts.length > 0) {{
      const scDiv = document.createElement('div');
      scDiv.className = 'stage-scripts';
      scDiv.style.marginTop = '10px';
      stage.scripts.forEach(n => {{
        const info = SCRIPTS.find(s => s.name === n);
        const a = document.createElement('a');
        a.href = '#';
        a.title = info ? info.desc : n;
        a.onclick = (e) => {{ e.preventDefault(); alert(`📄 ${{n}}\\n\\n${{info ? info.desc : ''}}\\n\\n路径: scripts/${{n}}`); }};
        a.textContent = n;
        scDiv.appendChild(a);
      }});
      body.appendChild(scDiv);
    }}
  }} else {{
    // Detail
    if (stage.detail) {{
      const detail = document.createElement('div');
      detail.className = 'stage-detail';
      detail.innerHTML = `<p>${{stage.detail}}</p>`;
      body.appendChild(detail);
    }}

    // Steps
    if (stage.steps && stage.steps.length > 0) {{
      const stepDiv = document.createElement('div');
      stepDiv.className = 'stage-detail';
      stepDiv.innerHTML = stage.steps.map(s => `<div class="stage-step"><h4>${{s.title}}</h4><div class="sdesc">${{s.desc}}</div>${{s.meta ? '<div class="smeta">'+s.meta+'</div>' : ''}}</div>`).join('');
      body.appendChild(stepDiv);
    }}

    // Gates
    if (stage.gates && stage.gates.length > 0) {{
      const typeMap = {{block:'gi-block',warn:'gi-warn',info:'gi-info',check:'gi-check'}};
      const labelMap = {{block:'🔴 FAIL',warn:'🟡 WARN',info:'🟢 INFO',check:'🔵 CHECK'}};
      const gDiv = document.createElement('div');
      gDiv.className = 'stage-gates';
      gDiv.innerHTML = stage.gates.map(g =>
        `<div class="gate-item ${{typeMap[g.type]||'gi-block'}}"><div class="gname">${{labelMap[g.type]||''}} ${{g.name}}</div><div class="gdesc">${{g.desc}}</div></div>`
      ).join('');
      body.appendChild(gDiv);
    }}

    // Scripts
    if (stage.scripts && stage.scripts.length > 0) {{
      const scDiv = document.createElement('div');
      scDiv.className = 'stage-scripts';
      stage.scripts.forEach(n => {{
        const info = SCRIPTS.find(s => s.name === n);
        const a = document.createElement('a');
        a.href = '#';
        a.title = info ? info.desc : n;
        a.onclick = (e) => {{ e.preventDefault(); alert(`📄 ${{n}}\\n\\n${{info ? info.desc : ''}}\\n\\n路径: scripts/${{n}}`); }};
        a.textContent = n;
        scDiv.appendChild(a);
      }});
      body.appendChild(scDiv);
    }}

    // Output
    if (stage.output) {{
      const out = document.createElement('div');
      out.className = 'stage-output';
      out.innerHTML = `<strong>📦 输出：</strong>${{stage.output}}`;
      body.appendChild(out);
    }}
  }}

  el.appendChild(body);
  pipeline.appendChild(el);

  if (stage.openDefault) el.classList.add('open');
}});

// Search
searchInput.addEventListener('input', () => {{
  const q = searchInput.value.trim().toLowerCase();
  let visible = 0;
  document.querySelectorAll('.stage').forEach(el => {{
    if (!q) {{ el.classList.remove('search-hidden'); visible++; return; }}
    const text = el.dataset.searchText || '';
    const bodyText = (el.querySelector('.stage-body')?.textContent || '').toLowerCase();
    if (text.includes(q) || bodyText.includes(q)) {{ el.classList.remove('search-hidden'); visible++; }}
    else {{ el.classList.add('search-hidden'); }}
  }});
  resultCount.textContent = q ? `${{visible}} 个结果` : `${{document.querySelectorAll('.stage:not(.search-hidden)').length}} 个`;
}});
searchInput.dispatchEvent(new Event('input'));

document.addEventListener('keydown', e => {{
  if ((e.ctrlKey||e.metaKey) && e.key==='f') setTimeout(()=>searchInput.focus(),50);
  if (e.key==='Escape') {{ searchInput.value=''; searchInput.dispatchEvent(new Event('input')); }}
}});

// ═══════════ Live Reload via SSE ═══════════
(function() {{
  const banner = document.getElementById('livereload-banner');
  // Check if --serve mode: page has ?port=XXXX or server URL
  const params = new URLSearchParams(window.location.search);
  const port = params.get('port');
  if (!port) return; // Not in --serve mode

  banner.classList.add('visible');
  banner.textContent = '🔄 实时更新已连接 — 修改 WORKFLOW.md 后页面自动刷新';

  const evtSource = new EventSource(`http://localhost:${{port}}/events`);
  evtSource.onmessage = (e) => {{
    if (e.data === 'reload') {{
      banner.textContent = '🔄 检测到 WORKFLOW.md 变更，正在刷新...';
      setTimeout(() => window.location.reload(), 300);
    }}
  }};
  evtSource.onerror = () => {{
    banner.textContent = '⚠️ 实时更新连接断开。重新运行 `python scripts/compile_sop_html.py --serve --watch`';
    banner.style.background = 'var(--orange-bg)';
    banner.style.color = 'var(--orange)';
  }};
}})();

console.log('✅ SOP Pipeline loaded:', STAGES.length, 'stages,', SCRIPTS.length, 'scripts');
</script>
</body>
</html>"""
    return html_content


# ──────────────────────────────────────────────────────────────
# 5. HTTP Server + Watch Mode
# ──────────────────────────────────────────────────────────────

class SOPHTTPHandler(http.server.SimpleHTTPRequestHandler):
    """自定义 handler，添加 SSE 端点"""
    _watch_events: list = []
    _directory: str = ""

    def __init__(self, *args, **kwargs):
        self.ext = self.__class__
        super().__init__(*args, directory=self.ext._directory, **kwargs)

    def do_GET(self):
        if self.path == "/events":
            self._handle_sse()
        elif self.path == "/":
            # 重定向到 sop_pipeline.html (或者生成带 port 参数的版本)
            html_path = (pathlib.Path(self.ext._directory) / "sop_pipeline.html").resolve()
            if html_path.exists():
                self._serve_html(html_path)
            else:
                self.send_error(404, "sop_pipeline.html not found. Run compile_sop_html.py first.")
        else:
            super().do_GET()

    def _handle_sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        # 初始连接消息
        self.wfile.write(b"data: connected\n\n")
        self.wfile.flush()
        # 轮询事件
        while True:
            if self.ext._watch_events:
                event = self.ext._watch_events.pop(0)
                data = f"data: {event}\n\n"
                try:
                    self.wfile.write(data.encode())
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    break
            else:
                time.sleep(0.5)

    def _serve_html(self, html_path: pathlib.Path):
        """serve 带 ?port= 参数的 HTML"""
        content = html_path.read_text(encoding="utf-8")
        # 注入 port 参数到 URL
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        # 如果 URL 没有 port 参数，返回时把端口信息放 cookie/URL
        self.wfile.write(content.encode("utf-8"))

    def log_message(self, format, *args):
        pass  # 安静


def watch_and_rebuild(output_path: pathlib.Path, events_list: list, rebuild_lock: threading.Lock):
    """监听 WORKFLOW.md 变化，变更时自动重新生成 HTML"""
    try:
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler
    except ImportError:
        print("[提示] watchdog 未安装。使用轮询模式（每秒检测）")
        poll_watch(output_path, events_list, rebuild_lock)
        return

    class WorkflowHandler(FileSystemEventHandler):
        def __init__(self, out_path, evt_list, lock):
            self.out_path = out_path
            self.evt_list = evt_list
            self.lock = lock
            self._debounce: float = 0

        def on_modified(self, event):
            if event.src_path.endswith("WORKFLOW.md"):
                now = time.time()
                if now - self._debounce < 1:
                    return
                self._debounce = now
                print(f"\n📝 WORKFLOW.md 已变更，重新生成 HTML...")
                time.sleep(0.5)  # 等系统写完成
                with self.lock:
                    html_content = generate_html(STAGES)
                    self.out_path.write_text(html_content, encoding="utf-8")
                print(f"[完成] 已重新生成: {self.out_path}")
                with self.lock:
                    self.evt_list.append("reload")

    event_handler = WorkflowHandler(output_path, events_list, rebuild_lock)
    observer = Observer()
    observer.schedule(event_handler, str(WORKFLOW_PATH.parent), recursive=False)

    print(f"[监听] 正在监听: {WORKFLOW_PATH}")
    print(f"   修改 WORKFLOW.md 后浏览器将自动刷新")
    observer.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


def poll_watch(output_path: pathlib.Path, events_list: list, rebuild_lock: threading.Lock):
    """轮询模式的文件监听（无 watchdog 时备用）"""
    last_mtime = WORKFLOW_PATH.stat().st_mtime if WORKFLOW_PATH.exists() else 0
    while True:
        time.sleep(1)
        if not WORKFLOW_PATH.exists():
            continue
        try:
            mtime = WORKFLOW_PATH.stat().st_mtime
        except OSError:
            continue
        if mtime != last_mtime:
            last_mtime = mtime
            time.sleep(0.5)
            print(f"\n📝 WORKFLOW.md 已变更，重新生成 HTML...")
            with rebuild_lock:
                html_content = generate_html(STAGES)
                output_path.write_text(html_content, encoding="utf-8")
            print(f"[完成] 已重新生成: {output_path}")
            with rebuild_lock:
                events_list.append("reload")


# ──────────────────────────────────────────────────────────────
# 6. CLI Entry Point
# ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="自渡动画工作室 SOP 流水线 HTML 生成器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python scripts/compile_sop_html.py                  # 生成 HTML
  python scripts/compile_sop_html.py --serve          # 生成 + HTTP 服务
  python scripts/compile_sop_html.py --watch          # 生成 + 服务 + 文件监听 + 热重载
  python scripts/compile_sop_html.py --port 8080      # 指定端口
  python scripts/compile_sop_html.py --output docs/sop.html  # 自定义输出路径
        """,
    )
    parser.add_argument("--output", "-o", default=str(DEFAULT_OUTPUT),
                        help=f"输出 HTML 路径 (默认: {DEFAULT_OUTPUT})")
    parser.add_argument("--port", "-p", type=int, default=8080,
                        help="HTTP 服务端口 (默认: 8080)")
    parser.add_argument("--serve", "-s", action="store_true",
                        help="启动 HTTP 服务（静态文件服务）")
    parser.add_argument("--watch", "-w", action="store_true",
                        help="监听 WORKFLOW.md 变更，自动刷新浏览器")
    parser.add_argument("--no-open", action="store_true",
                        help="不自动打开浏览器")
    args = parser.parse_args()

    output_path = pathlib.Path(args.output).resolve()

    # 生成 HTML
    print(f"[生成] SOP 流水线 HTML...")
    html_content = generate_html(STAGES)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_content, encoding="utf-8")
    print(f"[完成] 已生成: {output_path}")
    stage_count = len([s for s in STAGES if s['id']!='layer-overview'])
    script_count = len(SCRIPTS)
    gate_count = sum(len(s.get('gates',[])) for s in STAGES)
    print(f"   {stage_count} 个 Stage, {script_count} 个脚本, {gate_count} 道门禁")

    if not args.serve and not args.watch:
        return

    # Serve mode
    serve_dir = str(output_path.parent)
    SOPHTTPHandler._directory = serve_dir
    events_list: list = []
    rebuild_lock = threading.Lock()

    if args.watch:
        # 启动监听线程
        watch_thread = threading.Thread(
            target=watch_and_rebuild,
            args=(output_path, events_list, rebuild_lock),
            daemon=True,
        )
        watch_thread.start()

    # 启动 HTTP 服务
    server = http.server.HTTPServer(("0.0.0.0", args.port), SOPHTTPHandler)
    print(f"\n🌐 HTTP 服务已启动:")
    print(f"   本地:  http://localhost:{args.port}/?port={args.port}")
    if args.watch:
        print(f"   热重载已启用，修改 WORKFLOW.md 后浏览器自动刷新")
    else:
        print(f"   静态文件服务，手动刷新查看更新")

    if not args.no_open:
        url = f"http://localhost:{args.port}/?port={args.port}" if args.watch else f"http://localhost:{args.port}/"
        print(f"\n[打开] 正在打开浏览器...")
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n\n[停止] 服务已停止")
        server.shutdown()


if __name__ == "__main__":
    main()
