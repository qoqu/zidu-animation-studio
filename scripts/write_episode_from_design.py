"""
write_episode_from_design.py — 从设计JSON + episode_plan + 源小说生成剧本粗稿

v4.0.26 治本重构：分幕时长预算硬约束 + 台词底线 + 内容扫描门禁

输入:
  - designs/ep{N}_design.json    （设计元数据）
  - source/episode_plan.md       （三幕结构 + beat 标签，**来源**/**时长**/**场景数**支持加粗）
  - source/source_novel.md       （源小说原文）

输出:
  - episodes/第{N}集.md          （剧本粗稿，含台词/OS/动作/空镜/beat标签）

修复:
  1. 正则 \*{0,2} 支持 episode_plan.md 带 **加粗** 的字段名
  2. 章节引用解析支持 第 X-Y 章 范围
  3. beat标签枚举表写入SYSTEM_PROMPT禁止LLM自创标签
"""

import json
from common import setup_utf8_stdout, ep_pad
import os
import re
import sys
from pathlib import Path


# ══════════════════════════════════════════════
# 读取辅助
# ══════════════════════════════════════════════

def load_json(path):
    return json.loads(Path(path).read_text("utf-8"))


def find_project_root(path: str) -> str:
    p = Path(path).resolve()
    for parent in [p] + list(p.parents):
        if (parent / "ctl" / "project_spec.json").exists():
            return str(parent)
    return str(p)


def load_scene_assets(source_md_path: str) -> list[dict]:
    """从 source.md 读场景资产列表"""
    scenes = []
    path = Path(source_md_path)
    if not path.exists():
        return scenes
    text = path.read_text("utf-8")
    for m in re.finditer(r"^-\s+(S\d+)\s+(.+?)$", text, re.MULTILINE):
        code = m.group(1)
        name = m.group(2).strip()
        name = re.sub(r"\s*\[.*?\]\s*$", "", name).strip()
        if name:
            scenes.append({"code": code, "name": name})
    return scenes


def fuzzy_match_scene_name(name: str, name_to_code: dict) -> str:
    """模糊匹配场景名到资产编码"""
    if name in name_to_code:
        code = name_to_code[name]
        return f"{code} {name}"
    best_code, best_name, best_len = None, None, 0
    for aname, acode in name_to_code.items():
        if name in aname or aname in name:
            if len(aname) > best_len:
                best_code, best_name, best_len = acode, aname, len(aname)
        common = sum(1 for c in name if c in aname)
        if common >= 2 and (common / max(len(name), len(aname))) >= 0.3:
            if len(aname) > best_len:
                best_code, best_name, best_len = acode, aname, len(aname)
    if best_code:
        return f"{best_code} {best_name}"
    return f"⚠️ {name}（未匹配到资产）"


def load_novel_chapters(novel_path: str) -> list[dict]:
    text = Path(novel_path).read_text("utf-8")
    lines = text.split("\n")
    chapters = []
    current_ch = {"num": 0, "title": "", "lines": []}
    chapter_pattern = re.compile(r"^第(\d+)章")
    for line in lines:
        m = chapter_pattern.search(line.strip())
        if m:
            if current_ch["lines"]:
                chapters.append(current_ch)
            current_ch = {"num": int(m.group(1)), "title": line.strip(), "lines": []}
        else:
            current_ch["lines"].append(line)
    if current_ch["lines"]:
        chapters.append(current_ch)
    return chapters


def parse_episode_chapter_refs(plan_text: str, ep_num: int) -> list[int]:
    """从 episode_plan.md 提取章节号（**来源**：第 N-M 章）

    支持格式：
      **来源**：第 4-5 章  →  [4, 5]
      **来源**：第 3 章    →  [3]
      来源：第 2 章        →  [2]  （无加粗也支持）
    """
    num_str = ep_pad(ep_num)  # 不传 project_dir 时按 99 上限算（两位宽）
    pattern = rf"## Episode\s*{num_str}[^\n]*\n(.*?)(?=\n## Episode\s*\d+|\Z)"
    m = re.search(pattern, plan_text, re.DOTALL)
    if not m:
        return []
    section = m.group(1)
    cm = re.search(r"\*{0,2}来源\*{0,2}[：:]\s*第\s*(\d+)\s*(?:[~—\-]\s*\d+\s*)?章", section)
    if not cm:
        return []
    start = int(cm.group(1))
    rm = re.search(r"第\s*(\d+)\s*[~—\-]\s*(\d+)\s*章", section)
    if rm:
        return list(range(start, int(rm.group(2)) + 1))
    return [start]


def extract_episode_plan_section(plan_text: str, ep_num: int) -> str:
    num_str = ep_pad(ep_num)  # 不传 project_dir 时按 99 上限算（两位宽）
    pattern = rf"(## Episode\s*{num_str}[^\n]*\n.*?)(?=\n## Episode\s*\d+|\Z)"
    m = re.search(pattern, plan_text, re.DOTALL)
    return m.group(1).strip() if m else ""


def get_chapter_text(chapters: list[dict], chapter_nums: list[int]) -> str:
    texts = []
    for ch in chapters:
        if ch["num"] in chapter_nums:
            texts.append(f"--- {ch['title']} ---\n" + "\n".join(ch["lines"]))
    return "\n\n".join(texts) if texts else ""


# ══════════════════════════════════════════════
# v4.0.26 新增：分幕时长预算
# ══════════════════════════════════════════════

def _parse_beat_anchors(ep_plan_section: str) -> list[dict]:
    """从三幕结构设计的剧情段落中提取 beat 时间锚点

    解析格式如：
      1. **0-3s** [beat:opening_conflict] 描述...
      2. **3-10s** 描述...

    返回：[{'start': 0, 'end': 3, 'beat': 'opening_conflict'}, ...]
    """
    anchors = []
    if not ep_plan_section:
        return anchors
    pattern = re.compile(
        r"^\d+\.\s+\*\*(\d+)\s*[-~]\s*(\d+)s\*\*"
        r"(?:\s+\[beat:([^\]]+)\])?",
        re.MULTILINE
    )
    for m in pattern.finditer(ep_plan_section):
        anchors.append({
            "start": int(m.group(1)),
            "end": int(m.group(2)),
            "beat": m.group(3) or None,
        })
    return anchors


def _build_act_budget(beat_anchors: list[dict], total_duration: int) -> list[dict]:
    """把 beat 时间锚点聚合成段落预算

    规则：每段至少2镜，每镜平均3-6秒。
    如果两个连续锚点 beat 相同则合并。
    """
    budgets = []
    if not beat_anchors:
        return budgets
    merged = []
    for a in beat_anchors:
        if merged and merged[-1]["beat"] == a["beat"]:
            merged[-1]["end"] = a["end"]
        else:
            merged.append(dict(a))
    for seg in merged:
        duration = seg["end"] - seg["start"]
        shot_min = max(2, duration // 6)
        shot_max = max(3, duration // 3 + 1)
        budgets.append({
            "start": seg["start"],
            "end": seg["end"],
            "beat": seg["beat"] or "推进",
            "shot_min": shot_min,
            "shot_max": shot_max,
        })
    return budgets


# ══════════════════════════════════════════════
# LLM 调用（含回退链）
# ══════════════════════════════════════════════

DEFAULT_MODEL = "qwen3.7-plus-2026-05-26"

TEXT_MODEL_FALLBACK_CHAIN = [
    "qwen3.7-plus-2026-05-26",
    "qwen3.5-plus",
    "qwen3.5-plus-2026-04-12",
    "qwen3-max",
    "qwen3-max-2026-04-12",
    "qwen3.5-flash",
]


def _load_api_key() -> str:
    key = os.environ.get("DASHSCOPE_API_KEY", "")
    if key:
        return key
    env_path = Path(__file__).parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("DASHSCOPE_API_KEY"):
                return line.split("=", 1)[1].strip()
    return ""


def _call_llm_with_fallback(
    system_prompt: str,
    user_prompt: str,
    preferred_model: str = None,
) -> str:
    from openai import OpenAI, PermissionDeniedError
    api_key = _load_api_key()
    if not api_key:
        print("❌ DASHSCOPE_API_KEY 未设置", file=sys.stderr)
        sys.exit(1)

    chain = TEXT_MODEL_FALLBACK_CHAIN
    if preferred_model and preferred_model not in chain:
        chain = [preferred_model] + chain

    import httpx

    last_error = None
    for attempt, m in enumerate(chain):
        try:
            client = OpenAI(
                api_key=api_key,
                base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                http_client=httpx.Client(timeout=httpx.Timeout(180.0, connect=15.0)),
            )
            resp = client.chat.completions.create(
                model=m,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.7,
                max_tokens=6000,
            )
            if resp.choices:
                result = resp.choices[0].message.content.strip()
                if attempt > 0:
                    print(f"  ✓ 降级至 {m} 成功")
                return result
        except PermissionDeniedError as e:
            if "AllocationQuota.FreeTierOnly" in str(e):
                last_error = e
                print(f"  ↻ {m} 额度已耗尽")
                continue
            raise
        except Exception as e:
            last_error = e
            print(f"  ⚠ {m} 错误: {type(e).__name__}: {str(e)[:80]}，切下一个")
            continue

    print(f"❌ 所有模型均不可用。最后错误: {last_error}", file=sys.stderr)
    sys.exit(1)


def call_llm_for_episode(
    system_prompt: str, user_prompt: str, model: str = DEFAULT_MODEL,
) -> str:
    return _call_llm_with_fallback(system_prompt, user_prompt, preferred_model=model)


# ══════════════════════════════════════════════
# System Prompt — v4.0.28 动态加载 beat 枚举版
# ══════════════════════════════════════════════

from beat_tags import get_beat_groups_text

SYSTEM_PROMPT = None  # 懒加载

def _get_system_prompt() -> str:
    """构建 SYSTEM_PROMPT，beat 标签枚举从 config 动态加载"""
    global SYSTEM_PROMPT
    if SYSTEM_PROMPT is not None:
        return SYSTEM_PROMPT
    beat_enum = get_beat_groups_text()
    SYSTEM_PROMPT = f"""你是一个专业的漫剧编剧，擅长将网络小说改编为AI动画短视频剧本。

## 你的工作方式

你拿到的是：一集的三幕结构设计（含beat标签、冲突点、爽点、钩子）+ 对应的源小说章节原文。
你的任务是：按照改编规则，把小说原文重构为可拍摄的剧本。

## 核心改编原则

1. **改编不是翻译**：不按小说顺序一句句翻译。提取核心冲突、爽点、钩子，重新拼一个适合漫剧节奏的故事。
2. **尊重原剧情，不加戏**：核心剧情必须来自源小说。可以演绎（展开描写、转视觉化），不能加新角色/新事件/新冲突。
3. **台词是剧本的核心**：每集至少3句台词，每场景至少1-2句台词交互。台词总时长应占场景总时长的10%-25%。台词必须口语化，每句带冲突或信息增量。台词用 `角色名：台词` 格式。
4. **心理描写视觉化**：小说里的心理描写不能直接放在镜头行里。转成 OS独白（`【独白】内容，≤15字`）、闪回（`【闪回】画面描述，≤2秒`）、或表情特写。
5. **叙事句不能直接当镜头**：每个镜头行必须是观众能用眼睛看到的东西。
6. **每镜≤2角色**，独角戏≤总镜头20%。
7. **场景名必须来自可用场景资产列表**（user prompt 中提供），不可自创场景名。每个 `### 场景N：{{场景标题}}` 的 `{{场景标题}}` 必须是资产编码对应的地点名称（如 S02 秘书宿舍、S03 萧景珩总裁办公室）。
8. **本集场景数由 user prompt 的「场景数约束」指定，严格等于N个，不可多不可少。** 如果三幕结构设计中的场景名不在资产列表中，则从资产列表选等价场景。

## 输出格式

```
# 第{{N}}集：{{标题}}

> 核心冲突: {{一句话}}
> 设计说明: {{一句话}}
> 付费集: true/false

### 场景1：秘书宿舍
| 人物: 林晓琳
| 主技法: 情绪段落化

### SH01_01（0-3s）[beat:opening_conflict]
▲(特写) {{可拍的画面描述}}
角色名：{{台词}}
【独白】{{OS内容}}
```

**格式规则（强制）**：
- 每个镜头标题行必须带 `[beat:标签名]`
- beat标签从 `config/beat_tags_enum.json` 统一加载，**不可自创标签名**，当前枚举：
{beat_enum}
- SH01_01 必须用 opening 系标签
- 结尾最后一个镜头必须用 hook 系标签
- 景别词轮换使用：全景/中景/近景/特写/远景/中近景
- 动作行用 `▲(景别) ` 开头
- 台词行用 `角色名：` 开头
- OS独白用 `【独白】` 开头，≤15字
- 闪回用 `【闪回】` 开头，注明≤2秒
- 场景之间用 `---` 分隔

## 关键约束

- 对白+动作/特效 ≥ 7:3
- 每3句对话内必须搭配1个视觉化情节
- 连续2句以上台词且单句>15字=必须插1个情绪空镜
- 结尾必须有悬念钩子
- 不能出现AI无法拍摄的动作（物理细节交互、多人复杂动作、变形）

## 改编方法论

1. 从三幕结构中提取该集的核心冲突
2. 从源小说原文中找到对应的情节素材（冲突点、爽点、钩子、关键对话）
3. 用镜头重新叙事：把小说的叙事改为画面+台词+OS
4. 小说的对话要保留，但要精简
5. 小说的环境描写可以转为空镜
6. 小说的心理描写转为 OS/闪回/表情特写
7. 不需要的铺垫、过场——砍掉

记住：每一帧都可以在源小说里找到依据，但不是把小说每个字都映射到一个画面。
"""
    return SYSTEM_PROMPT


# ══════════════════════════════════════════════
# 剧本生成
# ══════════════════════════════════════════════

def build_episode(
    ep_num: int,
    project_root: str,
    model: str = DEFAULT_MODEL,
) -> str:
    """v4.0.26 治本：分幕时长预算硬约束 + 台词底线"""

    # 读取 project_spec 获取时长配置
    spec_path = Path(project_root) / "ctl" / "project_spec.json"
    default_duration = 90
    premium_duration = 120
    if spec_path.exists():
        try:
            spec = json.loads(spec_path.read_text("utf-8"))
            ep_cfg = spec.get("episode", {})
            default_duration = ep_cfg.get("default_duration", 90)
            premium_duration = ep_cfg.get("premium_duration", 120)
        except Exception:
            pass

    # 读取设计 JSON
    design_path = Path(project_root) / "designs" / f"ep{ep_pad(ep_num, project_root)}_design.json"
    if not design_path.exists():
        print(f"设计文件不存在: {design_path}")
        sys.exit(1)
    design = load_json(str(design_path))

    # 读取源小说
    novel_path = Path(project_root) / "source" / "source_novel.md"
    chapters = load_novel_chapters(str(novel_path)) if novel_path.exists() else []

    # 读取 episode_plan
    plan_path = Path(project_root) / "source" / "episode_plan.md"
    plan_text = plan_path.read_text("utf-8") if plan_path.exists() else ""

    # 提取该集的三幕结构 section
    ep_plan_section = extract_episode_plan_section(plan_text, ep_num)

    # 从 episode_plan 提取场景数约束（正则支持 **加粗** 和 无加粗）
    ep_scene_count = 0
    ep_scene_names = []
    if ep_plan_section:
        sc_m = re.search(r'\*{0,2}场景数\*{0,2}[：:]\s*(\d+)\s*[（(]?([^）)]*)[）)]?', ep_plan_section)
        if sc_m:
            ep_scene_count = int(sc_m.group(1))
            name_raw = sc_m.group(2).strip()
            if name_raw:
                ep_scene_names = [n.strip() for n in name_raw.split('/')]

    # 提取该集对应的源小说章节
    chapter_nums = parse_episode_chapter_refs(plan_text, ep_num)
    if not chapter_nums:
        total = len(chapters)
        if total > 0:
            start_ch = min(max(1, (ep_num - 1) * 2 + 1), total)
            end_ch = min(start_ch + 1, total)
            chapter_nums = list(range(start_ch, end_ch + 1))

    novel_text = get_chapter_text(chapters, chapter_nums)

    if not novel_text:
        print(f"⚠️ 未找到第{ep_num}集对应的源小说章节，将仅基于三幕结构生成")
    if not ep_plan_section:
        print(f"⚠️ 未找到第{ep_num}集的三幕结构，将仅基于设计JSON生成")

    # 确定本集时长：episode_plan 优先，其次 project_spec
    # 正则支持 **时长** （加粗）和 时长 （无加粗）
    ep_duration = default_duration
    if ep_plan_section:
        dur_m = re.search(r'\*{0,2}时长\*{0,2}[：:]\s*(\d+)s', ep_plan_section)
        if dur_m:
            ep_duration = int(dur_m.group(1))
    is_opening = (ep_num == 1)
    has_paywall = design.get("has_paywall", False)
    if not ep_plan_section or not re.search(r'\*{0,2}时长\*{0,2}', ep_plan_section or ''):
        ep_duration = premium_duration if (is_opening or has_paywall) else default_duration

    # 从 source.md 获取场景名→资产编码的映射
    source_md_path = Path(project_root) / "source" / "source.md"
    scene_assets = load_scene_assets(str(source_md_path))
    scene_name_to_code = {s['name']: s['code'] for s in scene_assets}

    # 提取分幕时长预算
    beat_anchors = _parse_beat_anchors(ep_plan_section)
    act_budget = _build_act_budget(beat_anchors, ep_duration)

    # ========================================================
    # 构建 user prompt — v4.0.26 分幕预算硬约束
    # ========================================================
    user_parts = []

    # 场景资产清单
    if scene_assets:
        user_parts.append("## 可用场景资产（场景名必须从此列表中选择）")
        user_parts.append("")
        for s in scene_assets:
            user_parts.append(f"  {s['code']} — {s['name']}")
        user_parts.append("")
        user_parts.append("**重要约束**：每个 `### 场景N：{场景标题}` 的 `{场景标题}` 必须从上述场景资产中选择，不可自创。")
        user_parts.append("举例：`### 场景1：秘书宿舍` ✓ | `### 场景1：起点` ✗")
        user_parts.append("")

    # 场景数约束
    if ep_scene_count > 0:
        user_parts.append(f"## 场景数约束（硬约束）")
        user_parts.append(f"本集三幕结构设计指定场景数 = {ep_scene_count}")
        if ep_scene_names:
            user_parts.append(f"指定场景: {' / '.join(ep_scene_names)}")
        user_parts.append(f"生成剧本的 `### 场景N` 数量必须严格等于{ep_scene_count}个，不可多不可少。")
        if ep_scene_names:
            resolved = [fuzzy_match_scene_name(n, scene_name_to_code) for n in ep_scene_names]
            user_parts.append(f"场景名优先使用指定场景名。如不在资产清单中，从可用场景资产列表中选等价场景。")
            user_parts.append(f"建议场景对应: {' / '.join(resolved)}")
        user_parts.append("")

    user_parts.append(f"## 时长规格")
    user_parts.append(f"本集总时长 = {ep_duration}秒（{'首集/付费集' if (is_opening or has_paywall) else '普通集'}）")
    user_parts.append(f"本集总镜头数建议: {ep_duration//5}-{ep_duration//3}镜")
    user_parts.append(f"时间轴从0秒连续到{ep_duration}秒，不能重叠，不能留白。")
    user_parts.append("")

    if act_budget:
        user_parts.append("## 分幕时长预算（硬约束 — 必须严格遵守）")
        user_parts.append("")
        user_parts.append("以下每段的时间范围和镜头数区间是硬约束，不可增减：")
        user_parts.append("")
        for seg in act_budget:
            user_parts.append(
                f"  {seg['start']}s → {seg['end']}s  "
                f"[beat:{seg['beat']}]  "
                f"镜头数={seg['shot_min']}-{seg['shot_max']}镜"
            )
        user_parts.append("")
        user_parts.append("节奏指导（参考）：")
        user_parts.append("- 开场冲突段（前1-2镜）：每镜可短至1-2s，加速节奏")
        user_parts.append("- 核心对峙/对话段：单镜可拉到5-8s，让台词有呼吸感")
        user_parts.append("- 动作/冲击段：每镜2-4s，快速切换")
        user_parts.append("")

    user_parts.append(f"## 台词约束（硬约束）")
    user_parts.append(f"本集至少3句台词，最多6句台词。")
    user_parts.append(f"每场景至少1-2句台词交互。")
    user_parts.append(f"台词要带冲突或信息增量——废话不要。")
    user_parts.append("")

    user_parts.append(f"## 设计元数据")
    user_parts.append(f"```json")
    user_parts.append(json.dumps(design, ensure_ascii=False, indent=2))
    user_parts.append(f"```")

    if ep_plan_section:
        user_parts.append(f"## 三幕结构设计")
        user_parts.append(ep_plan_section)

    if novel_text:
        if len(novel_text) > 15000:
            novel_text = novel_text[:15000] + "\n\n[... 原文截断 ...]"
        user_parts.append(f"## 源小说原文")
        user_parts.append(novel_text)

    user_parts.append(f"## 任务")
    user_parts.append(f"请根据以上材料，生成第{ep_num}集的完整剧本。严格遵循输出格式和分幕预算。")

    user_prompt = "\n\n---\n\n".join(user_parts)

    # 调 LLM
    print(f"  ⏳ 调 LLM ({model}) 生成第{ep_num}集剧本...")
    sp = _get_system_prompt()
    script = call_llm_for_episode(sp, user_prompt, model)

    if not script:
        print(f"  ❌ LLM 返回空内容", file=sys.stderr)
        sys.exit(1)

    # 清理 ```markdown 包裹
    script = script.strip()
    if script.startswith("```"):
        lines = script.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        script = "\n".join(lines)

    return script


# ══════════════════════════════════════════════
# 命令行入口
# ══════════════════════════════════════════════

if __name__ == "__main__":
    import builtins
    _orig_print = builtins.print
    def _flush_print(*a, **kw):
        kw.setdefault('flush', True)
        _orig_print(*a, **kw)
    builtins.print = _flush_print

    setup_utf8_stdout()

    if len(sys.argv) < 2:
        print("用法: python write_episode_from_design.py <集号> [--project-root <路径>] [--model <模型>]")
        print("示例: python write_episode_from_design.py 01")
        sys.exit(1)

    ep_num = int(sys.argv[1])
    project_root = "."
    model = DEFAULT_MODEL

    for i, arg in enumerate(sys.argv):
        if arg == "--project-root" and i + 1 < len(sys.argv):
            project_root = sys.argv[i + 1]
        elif arg == "--model" and i + 1 < len(sys.argv):
            model = sys.argv[i + 1]

    detected = find_project_root(project_root)
    if detected:
        project_root = detected
        print(f"项目根目录: {project_root}")

    script = build_episode(ep_num, project_root, model)

    output_dir = Path(project_root) / "episodes"
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"第{ep_pad(ep_num, project_root)}集.md"
    out_path.write_text(script, encoding="utf-8")
    shot_count = script.count("▲")
    scene_count = len(re.findall(r"### 场景\d+", script))
    print(f"粗稿已生成: {out_path}")
    print(f"   共 {shot_count} 镜 | {scene_count} 场景")
