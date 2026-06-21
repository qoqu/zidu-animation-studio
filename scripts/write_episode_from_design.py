"""
write_episode_from_design.py — 从设计JSON + episode_plan + 源小说生成剧本粗稿

v4.0.18 治本重构：LLM 驱动冲突提取 + 视觉化重构

输入:
  - designs/ep{N}_design.json    （设计元数据）
  - source/episode_plan.md       （三幕结构 + beat 标签）
  - source/source_novel.md       （源小说原文）

输出:
  - episodes/第{N}集.md          （剧本粗稿，含台词/OS/动作/空镜/beat标签）

工作方式:
  1. 从 episode_plan.md 提取该集三幕结构
  2. 从 source_novel.md 提取对应章节原文
  3. 将三幕结构 + 设计元数据 + 小说原文 + 改编规则一起喂给 LLM
  4. LLM 按 script-format-standard.md 规则输出剧本格式（含台词、OS、闪回、空镜）
"""

import json
from common import setup_utf8_stdout  # GBK 保护 (PowerShell)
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
    """从任意项目路径向上找 project_spec.json"""
    p = Path(path).resolve()
    for parent in [p] + list(p.parents):
        if (parent / "ctl" / "project_spec.json").exists():
            return str(parent)
    return str(p)


def load_novel_chapters(novel_path: str) -> list[dict]:
    """读取源小说并按章节分块"""
    text = Path(novel_path).read_text("utf-8")
    lines = text.split("\n")
    chapters = []
    current_ch = {"num": 0, "title": "", "lines": []}
    chapter_pattern = re.compile(r"^第(\d+)章")
    for i, line in enumerate(lines):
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
    """从 episode_plan.md 提取"对应高潮段"的章节号"""
    pattern = rf"## 第\s*{ep_num}\s*集[：:][^\n]*\n(.*?)(?=\n## 第\s*\d+\s*集[：:]|\Z)"
    m = re.search(pattern, plan_text, re.DOTALL)
    if not m:
        return []
    section = m.group(1)
    cm = re.search(r"对应高潮段[：:]\s*(.+)", section)
    if not cm:
        return []
    ref_text = cm.group(1).strip()
    return [int(n) for n in re.findall(r"\d+", ref_text)]


def extract_episode_plan_section(plan_text: str, ep_num: int) -> str:
    """从 episode_plan.md 提取该集的完整 section（含三幕结构）"""
    pattern = rf"(## 第\s*{ep_num}\s*集[：:][^\n]*\n.*?)(?=\n## 第\s*\d+\s*集[：:]|\Z)"
    m = re.search(pattern, plan_text, re.DOTALL)
    return m.group(1).strip() if m else ""


def get_chapter_text(chapters: list[dict], chapter_nums: list[int]) -> str:
    """拼接指定章节的原文"""
    texts = []
    for ch in chapters:
        if ch["num"] in chapter_nums:
            texts.append(f"--- {ch['title']} ---\n" + "\n".join(ch["lines"]))
    return "\n\n".join(texts) if texts else ""


# ══════════════════════════════════════════════
# LLM 调用
# ══════════════════════════════════════════════

DEFAULT_MODEL = "qwen3.7-plus"


def _load_api_key() -> str:
    """从环境变量或 .env 文件加载 DashScope API Key"""
    key = os.environ.get("DASHSCOPE_API_KEY", "")
    if key:
        return key
    env_path = Path(__file__).parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("DASHSCOPE_API_KEY"):
                return line.split("=", 1)[1].strip()
    return ""


def call_llm_for_episode(
    system_prompt: str,
    user_prompt: str,
    model: str = DEFAULT_MODEL,
) -> str:
    """调 LLM 生成剧本，返回 markdown 文本"""
    from openai import OpenAI
    api_key = _load_api_key()
    if not api_key:
        print("❌ DASHSCOPE_API_KEY 未设置", file=sys.stderr)
        sys.exit(1)
    client = OpenAI(
        api_key=api_key,
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.7,
        max_tokens=6000,
    )
    if resp.choices:
        return resp.choices[0].message.content.strip()
    return ""


# ══════════════════════════════════════════════
# System Prompt（改编规则约束）
# ══════════════════════════════════════════════

SYSTEM_PROMPT = """你是一个专业的漫剧编剧，擅长将网络小说改编为AI动画短视频剧本。

## 你的工作方式

你拿到的是：一集的三幕结构设计（含beat标签、冲突点、爽点、钩子）+ 对应的源小说章节原文。
你的任务是：按照改编规则，把小说原文重构为可拍摄的剧本。

## 核心改编原则

1. **改编不是翻译**：不按小说顺序一句句翻译。提取核心冲突、爽点、钩子，重新拼一个适合漫剧节奏的故事。
2. **尊重原剧情，不加戏**：核心剧情必须来自源小说。可以演绎（展开描写、转视觉化），不能加新角色/新事件/新冲突。
3. **台词是剧本的核心**：每集允许5句台词（悬疑/探案可到8句）。台词必须口语化，每句带冲突或信息增量。台词用 `角色名：台词` 格式。
4. **心理描写视觉化**：小说里的心理描写不能直接放在镜头行里。转成 OS独白（`【独白】内容，≤15字`）、闪回（`【闪回】画面描述，≤2秒`）、或表情特写。
5. **叙事句不能直接当镜头**：像"他心中挂念的只有两件事"这种抽象叙事，必须转为可拍的画面描述或删掉。每个镜头行必须是观众能用眼睛看到的东西。
6. **每镜≤2角色**，独角戏≤总镜头20%，场景≤3个。

## 输出格式（严格遵守，每个字段都不能省）

```
# 第{N}集：{标题}

> 核心冲突: {一句话}
> 设计说明: {一句话}
> 付费集: true/false（仅付费集写）

### 场景1：{场景标题}
| 人物: {角色A, 角色B}
| 主技法: {情绪段落化/能力展示/场景递进/反转堆叠}

### SH01_01（0-3s）[beat:opening_conflict]
▲(特写) {可拍的画面描述}
角色名：{台词}
【独白】{OS内容}

### SH01_02（3-6s）
▲(空镜) {环境画面}
▲(特写) {表情/道具特写}

### SH01_03（6-10s）[beat:underestimated]
▲(中景) {可拍的画面描述}

### 场景2：{场景标题}
| 人物: {角色A, 角色B}
| 主技法: {反转堆叠}

### SH02_01（10-15s）
▲(近景) {可拍的画面描述}

---
```

**格式规则（强制，缺一不可）**：
- **每个镜头必须有标题行**：`### SH{场景号}_{镜头号}（起秒-止秒s）[beat:标签名]`。时间轴必须连续不重叠，从0开始到该集总时长结束。beat标签从三幕结构中提取，没有beat标签的镜头标题行可以省略 `[beat:xxx]`，但 `### SH{场景号}_{镜头号}（起-止s）` 部分绝对不能省
- 景别词：全景/中景/近景/特写/远景/中近景，轮换使用避免重复
- 动作行用 `▲(景别) ` 开头
- 台词行用 `角色名：` 开头（不用引号）
- OS独白用 `【独白】` 开头，≤15字
- 闪回用 `【闪回】` 开头，注明≤2秒
- 场景之间用 `---` 分隔
- 不用 `※` `△` 等旧标记，统一用 `▲`

## 节奏规则

- 0-5秒：开场钩子（强反差/强悬念，3选1）
- 5-10秒：抛冲突
- 10-30秒：第一个爽点
- 30-80秒：冲突推进（对话+动作 ≥ 7:3）
- 80-90秒：钩子结尾
- 每集20-30镜（首集/付费集可到36镜）

## 关键约束

- 对白+动作/特效 ≥ 7:3（视觉画面不少于对话篇幅）
- 每3句对话内必须搭配1个视觉化情节
- 连续2句以上台词且单句>15字=必须插1个情绪空镜
- 结尾必须有悬念钩子
- 每个镜头的物体数≤3个
- 不能出现AI无法拍摄的动作（物理细节交互、多人复杂动作、变形）

## 改编方法论

1. 从三幕结构中提取该集的核心冲突
2. 从源小说原文中找到对应的情节素材（冲突点、爽点、钩子、关键对话）
3. 用镜头重新叙事：把小说的叙事改为画面+台词+OS
4. 小说的对话要保留（转成 `角色名：台词` 格式），但要精简到5句以内
5. 小说的环境描写可以转为空镜
6. 小说的心理描写转为 OS/闪回/表情特写
7. 不需要的铺垫、过场、背景解释——砍掉

记住：你是在重构，不是在翻译。每一帧都可以在源小说里找到依据，但不是把小说每个字都映射到一个画面。
"""


# ══════════════════════════════════════════════
# 剧本生成
# ══════════════════════════════════════════════

def build_episode(
    ep_num: int,
    project_root: str,
    model: str = DEFAULT_MODEL,
) -> str:
    """v4.0.18 治本：LLM 驱动剧本生成"""

    # 读取设计 JSON
    design_path = Path(project_root) / "designs" / f"ep{ep_num:02d}_design.json"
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

    # 提取该集对应的源小说章节
    chapter_nums = parse_episode_chapter_refs(plan_text, ep_num)
    if not chapter_nums:
        # fallback: 按集号比例估算
        total = len(chapters)
        if total > 0:
            start_ch = min(max(1, (ep_num - 1) * 2 + 1), total)
            end_ch = min(start_ch + 1, total)
            chapter_nums = list(range(start_ch, end_ch + 1))

    novel_text = get_chapter_text(chapters, chapter_nums)

    if not novel_text:
        print(f"⚠️ 未找到第{ep_num}集对应的源小说章节（章节号: {chapter_nums}），将仅基于三幕结构生成")
    if not ep_plan_section:
        print(f"⚠️ 未找到第{ep_num}集的三幕结构，将仅基于设计JSON生成")

    # 构建 user prompt
    user_parts = []
    user_parts.append(f"## 设计元数据\n```json\n{json.dumps(design, ensure_ascii=False, indent=2)}\n```")
    if ep_plan_section:
        user_parts.append(f"## 三幕结构设计\n{ep_plan_section}")
    if novel_text:
        # 截断到 15000 字避免超长
        if len(novel_text) > 15000:
            novel_text = novel_text[:15000] + "\n\n[... 原文截断 ...]"
        user_parts.append(f"## 源小说原文\n{novel_text}")
    user_parts.append(f"## 任务\n请根据以上材料，生成第{ep_num}集的完整剧本。严格遵循输出格式。")
    user_prompt = "\n\n---\n\n".join(user_parts)

    # 调 LLM
    print(f"  ⏳ 调 LLM ({model}) 生成第{ep_num}集剧本...")
    script = call_llm_for_episode(SYSTEM_PROMPT, user_prompt, model)

    if not script:
        print(f"  ❌ LLM 返回空内容", file=sys.stderr)
        sys.exit(1)

    # 清理：去掉可能的 ```markdown 包裹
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

    # 自动发现项目根
    detected = find_project_root(project_root)
    if detected:
        project_root = detected
        print(f"项目根目录: {project_root}")

    script = build_episode(ep_num, project_root, model)

    # 写入
    output_dir = Path(project_root) / "episodes"
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"第{ep_num:02d}集.md"
    out_path.write_text(script, encoding="utf-8")
    shot_count = script.count("▲")
    scene_count = len(re.findall(r"### 场景\d+", script))
    print(f"粗稿已生成: {out_path}")
    print(f"   共 {shot_count} 镜 | {scene_count} 场景")
