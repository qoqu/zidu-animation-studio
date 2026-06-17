#!/usr/bin/env python3
"""
check_episode.py — 统一校验器
================================
所有校验规则集中在 episode_constraints.json 中管理。
本脚本只包含规则引擎逻辑，规则层与校验层彻底分离。

用法:
  # 校验单集
  python check_episode.py 第01集.md

  # 全目录扫描
  python check_episode.py --scan episodes/

  # 自动降级（AI可行性 + 手部动作）
  python check_episode.py 第01集.md --auto-fix

  # 指定设计文件目录
  python check_episode.py 第01集.md --design-dir designs/
"""

import re
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
import json
import argparse
import sys
from pathlib import Path

from common import is_paywall_episode

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

# ── 路径 ──
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent  # 自渡动画工作室 (zidu-animation-studio)
DEFAULT_RULES = SKILL_DIR / "rules" / "episode_constraints.json"


# ══════════════════════════════════════════════
# 约束加载
# ══════════════════════════════════════════════

class ConstraintLoader:
    def __init__(self, rules_path: str | Path | None = None):
        self.path = Path(rules_path) if rules_path else DEFAULT_RULES
        self.data = self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            print(f"[ERROR] 约束文件不存在: {self.path}")
            sys.exit(1)
        return json.loads(self.path.read_text("utf-8"))

    def get_pronoun_rules(self) -> dict:
        return self.data.get("pronoun_rules", {})

    def get_structure_rules(self) -> dict:
        return self.data.get("structure_rules", {})

    def get_crowd_shot_exception(self) -> dict:
        return self.data.get("structure_rules", {}).get("crowd_shot_exception", {})

    def get_dialogue_flexibility(self) -> dict:
        return self.data.get("structure_rules", {}).get("dialogue_flexibility", {})

    def get_ai_feasibility(self) -> dict:
        return self.data.get("ai_feasibility", {})

    def get_exception_eps(self) -> list[str]:
        """统一从 paywall_rules.exception_eps 读取例外集编号清单"""
        return self.data.get("paywall_rules", {}).get("exception_eps", [])

    def get_auto_fix(self) -> dict:
        return self.data.get("auto_fix", {})


# ══════════════════════════════════════════════
# 剧本解析器（通用）
# ══════════════════════════════════════════════

class EpisodeParser:
    """解析剧本文件为结构化数据"""

    def __init__(self, filepath: str | Path):
        self.filepath = Path(filepath)
        self.text = self.filepath.read_text("utf-8")
        self.lines = self.text.split("\n")

        self.scenes: list[dict] = []  # 场景列表
        self.shot_lines: list[str] = []  # ▲行原文
        self.shot_context: list[dict] = []  # 每镜对应场景信息
        self.shot_to_line: list[int] = []  # 每镜对应文件行号
        self.character_counts: dict = {}  # 每集角色名统计
        self.shot_types: list[str] = []  # 每镜提取的景别

        self._parse()

    def _parse(self):
        current_scene = {"num": "?", "title": "", "chars": [], "start_line": 0}

        for i, line in enumerate(self.lines):
            stripped = line.strip()

            # 场景标题
            m = re.search(r"^###\s*场景([\d\w]+)[：:]\s*(.*)", stripped)
            if m:
                current_scene = {
                    "num": m.group(1),
                    "title": m.group(2).strip(),
                    "chars": [],
                    "start_line": i
                }
                self.scenes.append(current_scene)
                continue

            # 场景元数据行（角色列表）
            if "| 人物:" in stripped or "｜ 人物:" in stripped:
                part = stripped.split("人物:", 1)[-1].split("：", 1)[-1].strip()
                chars = [c.strip() for c in re.split(r"[,、，]", part) if c.strip()]
                current_scene["chars"] = chars
                for c in chars:
                    self.character_counts[c] = self.character_counts.get(c, 0) + 1
                continue

            # ▲动作行
            if stripped.startswith("▲") or stripped.startswith("\u25b2"):
                self.shot_lines.append(stripped)
                self.shot_context.append({
                    "scene_num": current_scene["num"],
                    "scene_title": current_scene["title"],
                    "chars": list(current_scene["chars"]),
                })
                self.shot_to_line.append(i)
                # 提取景别关键词
                st = self._extract_shot_type(stripped)
                self.shot_types.append(st)
                continue

        # 最后统计——计算各场景角色数
        for sc in self.scenes:
            sc["char_count"] = len(sc["chars"])

        # 自动提取角色：对缺少|人物:元数据的场景，从对话行提取角色名
        # 匹配格式「角色名：」「角色名（冷声）：」等
        for sc in self.scenes:
            if not sc["chars"]:
                scene_text = "".join(self.lines[sc["start_line"]:])
                # 当前场景到下一个场景之间
                next_start = None
                for s in self.scenes:
                    if s["start_line"] > sc["start_line"]:
                        next_start = s["start_line"]
                        break
                if next_start:
                    scene_text = "".join(self.lines[sc["start_line"]:next_start])
                else:
                    scene_text = "".join(self.lines[sc["start_line"]:])

                # 找对话行头部的角色名（非空镜、非#注释行）
                dialogue_chars = re.findall(
                    r"^([\u4e00-\u9fa5]{2,4})(?:[（(][^）)]*[）)])?[：:]\s*",
                    scene_text, re.MULTILINE
                )
                for c in dialogue_chars:
                    if c not in sc["chars"]:
                        sc["chars"].append(c)
                        self.character_counts[c] = self.character_counts.get(c, 0) + 1

                sc["char_count"] = len(sc["chars"])

        # 把自动提取的角色同步到已有shot_context中
        for sc in self.scenes:
            for ctx in self.shot_context:
                if ctx["scene_num"] == sc["num"]:
                    if not ctx["chars"]:
                        ctx["chars"] = list(sc["chars"])

    @staticmethod
    def _extract_shot_type(text: str) -> str:
        """从▲行中提取景别关键词，默认返回 '不明'"""
        type_map = {
            "特写": "CU", "近景": "MCU", "中近景": "MCU",
            "中景": "MS", "全景": "FS", "远景": "WS",
            "大特写": "ECU", "极远景": "EWS",
        }
        for kw, code in type_map.items():
            if kw in text:
                return code
        return "不明"

    def get_stripped_at(self, idx: int) -> str:
        return re.sub(r"^[▲▽]+\s*", "", self.shot_lines[idx]).strip()

    def count_shots_in_scene(self, scene_num: str) -> int:
        return sum(1 for ctx in self.shot_context if ctx["scene_num"] == scene_num)

    def get_scene_blocks(self) -> list[dict]:
        blocks = []
        current_text = []
        current_scene = None
        for i, line in enumerate(self.lines):
            stripped = line.strip()
            m = re.search(r"^###\s*场景([\d\w]+)[：:]\s*(.*)", stripped)
            if m:
                if current_scene is not None:
                    blocks.append({"scene": current_scene, "text": "\n".join(current_text)})
                current_scene = {"num": m.group(1), "title": m.group(2).strip()}
                current_text = [stripped]
            elif current_scene is not None:
                current_text.append(stripped)
        if current_scene is not None:
            blocks.append({"scene": current_scene, "text": "\n".join(current_text)})
        return blocks


# ══════════════════════════════════════════════
# 设计文件加载
# ══════════════════════════════════════════════

def load_design(ep_num: int, design_dir: str | Path | None = None) -> dict | None:
    if design_dir:
        base = Path(design_dir)
    else:
        # 无 --design-dir 时不回退硬编码路径，直接跳过设计文件校验
        return None
    path = base / f"ep{ep_num:02d}_design.json"
    if not path.exists():
        return None
    return json.loads(path.read_text("utf-8"))


# ══════════════════════════════════════════════
# 校验引擎
# ══════════════════════════════════════════════

class CheckerEngine:
    def __init__(self, constraints: ConstraintLoader):
        self.cn = constraints
        self.pronoun_rules = constraints.get_pronoun_rules()
        self.struct_rules = constraints.get_structure_rules()
        self.ai = constraints.get_ai_feasibility()

        # 编译AI模式
        self._dangerous_compiled = {}
        for cat, pats in self.ai.get("dangerous_patterns", {}).items():
            if isinstance(pats, dict):
                # new format: {patterns: [...], required_shot_types: [...], ...}
                compiled_pats = [re.compile(p) for p in pats.get("patterns", [])]
                self._dangerous_compiled[cat] = {
                    "patterns": compiled_pats,
                    "required_shot_types": pats.get("required_shot_types", []),
                    "note": pats.get("note", ""),
                }
            elif isinstance(pats, list):
                # old format (fallback)
                self._dangerous_compiled[cat] = {
                    "patterns": [re.compile(p) for p in pats],
                    "required_shot_types": [],
                    "note": "",
                }

        self._warning_compiled = {}
        for cat, pats in self.ai.get("warning_patterns", {}).items():
            self._warning_compiled[cat] = [re.compile(p) for p in pats]

        self.skip_prefixes = self.ai.get("skip_prefixes", [])

        # 景别缓解规则
        self._shot_type_mitigations = {}
        mitigations = self.ai.get("shot_type_mitigations", {})
        self._shot_type_re = re.compile(r"^\((.+?)\)")
        for cat, rule in mitigations.items():
            self._shot_type_mitigations[cat] = rule  # {reduced_to, when_shot_types}

        # 非视觉内容检测
        self._non_visual_compiled = {}
        for cat, pats in self.ai.get("non_visual_content", {}).items():
            self._non_visual_compiled[cat] = [re.compile(p) for p in pats]

    def _extract_shot_type(self, line: str) -> str:
        """从镜头行提取景别标记"""
        m = self._shot_type_re.search(line)
        return m.group(1) if m else ""

    # ── 1. 代词检查 ──
    def check_pronouns(self, parser: EpisodeParser) -> list[dict]:
        if not self.pronoun_rules.get("enabled", True):
            return []

        forbidden = self.pronoun_rules.get("forbidden_words", ["她", "他"])
        issues = []

        for i, line in enumerate(parser.shot_lines):
            ctx = parser.shot_context[i]
            if len(ctx["chars"]) < 2:
                continue  # 单人场景不查代词

            stripped = parser.get_stripped_at(i)
            # 跳过对话/OS/VO行：角色名+括号+冒号格式（含(OS)/(VO)/语气提示）
            # 对话、内心独白(OS)、旁白(VO)中的代词是角色自然语言，豁免
            if re.match(r"^[\u4e00-\u9fa5]{1,6}(?:[（(][^）)]*[）)])?[：:]", stripped):
                continue

            # 非对白行：如果含冒号（仅有格式描述中的冒号），
            # 冒号后的内容当作对话/OS/VO豁免
            colon_pos = stripped.find('：')
            if colon_pos >= 0:
                check_part = stripped[:colon_pos]
            else:
                check_part = stripped

            counts = {w: check_part.count(w) for w in forbidden}
            total = sum(counts.values())
            if total > 0:
                detail = " ".join(f"{w}×{c}" for w, c in counts.items() if c > 0)
                issues.append({
                    "line": parser.shot_to_line[i] + 1,
                    "text": stripped[:50],
                    "violation": f"代词违规 [{detail}]",
                })

        return issues

    # ── 2. 场景数检查（vs设计文件） ──
    def check_scene_count(self, parser: EpisodeParser, design: dict | None) -> list[dict]:
        if not design:
            return []

        issues = []
        max_scenes = design.get("scene_count_max", 3)
        actual = len(parser.scenes)

        if actual > max_scenes:
            issues.append({
                "violation": f"场景超限",
                "detail": f"实际 {actual} 场 > 设计上限 {max_scenes} 场，多出 {actual - max_scenes} 场注水"
            })

        # 必需场景检查（仅报告数量不一致的提示，不依赖关键词匹配）
        # 设计文件的 required_scenes 是内容方向的描述，不是关键词白名单
        # 场景数在范围内就算通过

        return issues

    # ── 3. 钩子检查 ──
    def check_hook(self, parser: EpisodeParser, design: dict | None) -> list[dict]:
        """
        钩子检查：验证结尾场景有实际内容。
        设计文件的 end_hook 是内容方向描述，AI 难以通过关键词判断钩子是否呈现。
        宽松策略：只要结尾场景有▲动作行，就算通过。
        """
        if not design or not design.get("end_hook"):
            return []

        issues = []
        if parser.scenes:
            last_scene = parser.scenes[-1]
            # 计算最后一个场景中的▲行数
            last_scene_shots = 0
            for ctx in parser.shot_context:
                if ctx["scene_num"] == last_scene["num"]:
                    last_scene_shots += 1

            if last_scene_shots == 0:
                issues.append({
                    "violation": "结尾场景无内容",
                    "detail": f"最后一个场景 '{last_scene['title']}' 没有▲动作行"
                })
        else:
            issues.append({
                "violation": "无场景",
                "detail": "剧本中未检测到场景"
            })

        return issues

    # ── 4. 结构检查（独角戏比、镜数等，含付费集放宽） ──
    def check_structure(self, parser: EpisodeParser, design: dict | None = None) -> list[dict]:
        issues = []
        rules = self.struct_rules
        total_shots = len(parser.shot_lines)

        # 镜数范围（付费集豁免 + exception_eps 豁免）
        is_paywall = False
        is_exception_ep = False
        if design:
            is_paywall, _ = is_paywall_episode(design.get("ep", 0), design)
            ep_num = design.get("ep", 0)
            # exception_eps 来自约束 JSON
            exception_list = self.cn.get_exception_eps()
            is_exception_ep = str(ep_num).zfill(2) in exception_list

        sc = rules.get("shot_count", {})
        if is_paywall or is_exception_ep:
            min_shots = sc.get("default_min", 18)
            max_shots = sc.get("exception_max", 38)
        else:
            min_shots = sc.get("default_min", 18)
            max_shots = sc.get("default_max", 30)
        if total_shots < min_shots:
            issues.append({
                "violation": "镜数不足",
                "detail": f"总镜数 {total_shots} 低于最小值 {min_shots}"
            })
        elif total_shots > max_shots:
            issues.append({
                "violation": "镜数过多",
                "detail": f"总镜数 {total_shots} 超过最大值 {max_shots}"
            })

        # ── 群像反应检查（含景别验证）──
        crowd_rules = self.struct_rules.get("crowd_shot_exception", {})
        if crowd_rules.get("enabled", False):
            crowd_count = 0
            restricted_types = tuple(crowd_rules.get("restricted_shot_types", ["CU", "ECU", "MCU"]))
            type_violations = []
            for i, ctx in enumerate(parser.shot_context):
                if len(ctx["chars"]) > 2:
                    # 群像镜定义：镜头文本中实际出现≥3个角色名
                    # 场景角色列表≠镜头内角色。3人场景中的双人对话镜不算群像镜
                    shot_text = parser.shot_lines[i] if i < len(parser.shot_lines) else ""
                    chars_in_shot = sum(1 for c in ctx["chars"] if c in shot_text)
                    if chars_in_shot < 3:
                        continue
                    crowd_count += 1
                    shot_type = parser.shot_types[i] if i < len(parser.shot_types) else "不明"
                    if shot_type in restricted_types:
                        type_violations.append(
                            f"  镜{i+1} L{parser.shot_to_line[i]+1}: {shot_type}（群像镜禁止{shot_type}）"
                        )
            max_crowd = crowd_rules.get("per_episode_limit", 2)
            if crowd_count > max_crowd:
                issues.append({
                    "violation": "群像镜超限",
                    "detail": f"群像镜 {crowd_count}，单集上限 {max_crowd}"
                })
            if type_violations:
                issues.append({
                    "violation": "群像镜景别违规",
                    "detail": "群像镜仅允许 WS/FS（全景/远景），禁止中景及以上:\n" + "\n".join(type_violations[:3])
                })

        # 设计标记：允许独角戏
        solo_allowed = design.get("solo_scene_allowed", False) if design else False
        max_solo_ratio = rules.get("solo_max_ratio", 0.2)
        max_consecutive = rules.get("consecutive_solo_max", 3)
        # 按单镜头实际出现的角色名计算独角戏，而非按场景角色数
        solo_shots = 0
        for i, ctx in enumerate(parser.shot_context):
            shot_text = parser.get_stripped_at(i)
            scene_chars = ctx["chars"]
            matched_chars = [c for c in scene_chars if c in shot_text]
            if len(matched_chars) <= 1:
                solo_shots += 1
        solo_ratio = solo_shots / max(total_shots, 1)

        if solo_ratio > max_solo_ratio and not solo_allowed:
            issues.append({
                "violation": "独角戏占比过高",
                "detail": f"独角戏 {solo_shots}/{total_shots} = {solo_ratio:.0%}，上限 {max_solo_ratio:.0%}"
            })
        elif solo_ratio > max_solo_ratio and solo_allowed:
            # 设计允许，标记为信息提示而非警告
            issues.append({
                "violation": "独角戏占比高（设计允许）",
                "detail": f"独角戏 {solo_shots}/{total_shots} = {solo_ratio:.0%}（设计标记允许，此条仅作记录）"
            })

        # 连续独角戏
        consecutive = 0
        for ctx in parser.shot_context:
            if len(ctx["chars"]) <= 1:
                consecutive += 1
            else:
                consecutive = 0
            if consecutive > max_consecutive and not solo_allowed:
                issues.append({
                    "violation": "连续独角戏过长",
                    "detail": f"同一角色连续 {consecutive} 镜独角戏，上限 {max_consecutive} 镜"
                })
                break

        # ── 对白弹性检查 ──
        dialogue_rules = self.struct_rules.get("dialogue_flexibility", {})
        if dialogue_rules.get("enabled", False):
            # 台词行判定：行首为1-6个中文字符（角色名），后跟冒号和至少4个字符的台词
            # 排除▲动作行（以▲/△开头）和#注释行
            # 注：shot_lines 列表只含▲开头的动作行，但每行内部会包含"特写：xxx"格式被误判
            # 修复：重新从原文按行扫描，识别"行首角色名 + 冒号 + 台词"模式
            dialogue_lines = []
            dialogue_re = re.compile(r'^[\u4e00-\u9fa5]{1,6}(?:[（(][^）)]*[）)])?[：:][^：:]{2,}')
            for raw_line in parser.lines:
                s = raw_line.strip()
                # 排除：动作行（▲/△）、注释行（#）、场景标题、人物元数据、空镜标记
                if not s or s.startswith('#') or s.startswith('▲') or s.startswith('△') or s.startswith('【') or s.startswith('---') or s.startswith('|'):
                    continue
                if dialogue_re.match(s):
                    dialogue_lines.append(s)
            dialogue_count = len(dialogue_lines)
            default_max = dialogue_rules.get("default_max", 5)
            flex_max = dialogue_rules.get("flexible_max", 8)
            if dialogue_count > flex_max:
                issues.append({
                    "violation": "台词超弹性上限",
                    "detail": f"台词 {dialogue_count} 句，弹性上限 {flex_max} 句"
                })
            elif dialogue_count > default_max:
                # 检查空镜插入情况
                issues.append({
                    "violation": "台词超基本目标（需检查空镜插值）",
                    "detail": f"台词 {dialogue_count} 句，基本目标 {default_max} 句。超过的部分每2句后需插1个情绪空镜。"
                })

        # 动作+对白占比
        min_ad_ratio = rules.get("action_dialogue_min_ratio", 0.7)
        non_empty = [l for l in parser.shot_lines if len(parser.get_stripped_at(parser.shot_lines.index(l))) > 2]
        if len(non_empty) / max(total_shots, 1) < min_ad_ratio:
            ratio = len(non_empty) / max(total_shots, 1)
            issues.append({
                "violation": "有效内容占比不足",
                "detail": f"有效镜占比 {ratio:.0%}，目标 ≥{min_ad_ratio:.0%}"
            })

        return issues

    # ── 5. 付费集判定 ──
    def check_paywall_status(self, parser: EpisodeParser, design: dict | None = None) -> list[dict]:
        if not design:
            return []
        ep_num = design.get("ep", 0)
        is_pw, reasons = is_paywall_episode(ep_num, design)
        issues = []

        if is_pw:
            pw_req = self.cn.data.get("paywall_rules", {}).get("paywall_requirements", {})
            # 付费集必须有强钩子
            if pw_req.get("must_have_end_hook", False):
                if not design.get("end_hook"):
                    issues.append({
                        "violation": "付费集缺结尾钩子",
                        "detail": f"EP{ep_num:02d} 为付费集但 design 未设 end_hook"
                    })
            # 付费集结尾场景必须扎实
            if parser.scenes:
                last_scene = parser.scenes[-1]
                last_scene_shots = sum(
                    1 for ctx in parser.shot_context
                    if ctx["scene_num"] == last_scene["num"]
                )
                if last_scene_shots < 3:
                    issues.append({
                        "violation": "付费集结尾场景过薄",
                        "detail": f"付费集结尾场景仅 {last_scene_shots} 镜, 建议 >=3 镜打造强钩子"
                    })

            issues.append({
                "violation": "付费集（自动识别）",
                "detail": f"EP{ep_num:02d} 经由位置门禁判定为付费集, 自动获得镜数上限放宽"
            })

        return issues

    # ── 6. AI可行性检查（❌ + ⚠️） ──
    # ── 7. 一句话梗概检查（从 project_spec.json 读取）
    def check_logline(self, project_spec_path: str | Path | None = None) -> list[dict]:
        """读取 project_spec.json 检查是否有有效的 logline 字段"""
        issues = []
        if project_spec_path is None:
            # 默认路径：查找项目目录下的 project_spec.json
            return []
        spec_path = Path(project_spec_path)
        if not spec_path.exists():
            issues.append({
                "violation": "一句话梗概（project_spec.json 未找到）",
                "detail": f"文件不存在: {spec_path}"
            })
            return issues
        try:
            spec = json.loads(spec_path.read_text("utf-8"))
            logline = spec.get("logline", {})
            value = logline.get("value", "")
            if not value or len(value.strip()) < 10:
                issues.append({
                    "violation": "一句话梗概（logline 缺失或无效）",
                    "detail": "格式要求：一个[身份]的主角，想要[目标]，但遇到了[阻碍]。当前值: " + (value[:60] if value else "空")
                })
        except Exception as e:
            issues.append({
                "violation": "一句话梗概（读取错误）",
                "detail": str(e)
            })
        return issues

    # ── 调性检查（C 通道门禁）──
    # 读取 project_spec.json.genre.narrative_tone
    # - tone 缺失 → 警告（不阻塞）
    # - user_confirmed=False → 警告
    # - low_confidence=True → 警告
    # - color 不在 tone_shot_templates.json 枚举里 → 警告
    def check_narrative_tone(self, project_spec_path: str | Path | None = None) -> list[dict]:
        issues = []
        if project_spec_path is None:
            return []
        spec_path = Path(project_spec_path)
        if not spec_path.exists():
            issues.append({
                "violation": "调性检查（project_spec.json 未找到）",
                "level": "warn",
                "detail": f"文件不存在: {spec_path}。调性门禁不生效。",
            })
            return issues
        try:
            spec = json.loads(spec_path.read_text("utf-8"))
        except Exception as e:
            issues.append({
                "violation": "调性检查（读取错误）",
                "level": "warn",
                "detail": str(e),
            })
            return issues
        genre = spec.get("genre", {})
        tone = genre.get("narrative_tone")
        if not tone or not isinstance(tone, dict):
            issues.append({
                "violation": "调性检查（narrative_tone 缺失）",
                "level": "warn",
                "detail": "project_spec.json.genre.narrative_tone 为空。**必须先运行 adapt_novel.py**让调性推断逻辑起效。建议在 design_episode.py 走 C 通道确认后再写剧本。",
            })
            return issues
        # user_confirmed 检查
        if not tone.get("user_confirmed", False):
            issues.append({
                "violation": "调性检查（用户未确认）",
                "level": "warn",
                "detail": f"调性「{tone.get('label', '?')}」未走 C 通道确认。下游空镜风格/调性验收不能走默认 fallback。",
            })
        # low_confidence 检查
        if tone.get("low_confidence", False):
            issues.append({
                "violation": "调性检查（低置信度）",
                "level": "warn",
                "detail": f"调性「{tone.get('label', '?')}」为低置信度推断（短文本/信号不足）。强烈建议人工复核后写回 user_confirmed=true。",
            })
        # color 枚举检查
        valid_colors = {"冷调", "暖调", "暗色", "灰调", "明快", "未识别"}
        color = tone.get("color")
        if color and color not in valid_colors:
            issues.append({
                "violation": "调性检查（color 枚举越界）",
                "level": "warn",
                "detail": f"color={color!r} 不在合法枚举 {valid_colors}。请修正 spec.json 或扩展 tone_shot_templates.json。",
            })
        return issues

    # ── 调性→空镜外观映射 ──
    # 读 rules/tone_shot_templates.json + project_spec.json.genre.narrative_tone.color
    # 返回该 color 对应的空镜外观描述
    # 可供 write_episode_from_design.py / prompt 编译期调用
    def get_tone_shot_template(self, project_spec_path: str | Path | None = None) -> dict:
        """返回当前项目调性对应的空镜外观模板。未配置时返回 _fallback"""
        # skill 根目录 = check_episode.py 所在目录的上一级
        skill_root = Path(__file__).parent.parent
        template_path = skill_root / "rules" / "tone_shot_templates.json"
        fallback = {"label": "未识别", "base_palette": "中性灰", "lighting": "标准三点布光",
                    "mood_keywords": ["中性"], "empty_shot_appearance": "中性灰调，标准三点布光",
                    "color_hex_hint": ["#888888"]}
        if not template_path.exists():
            return fallback
        try:
            templates = json.loads(template_path.read_text("utf-8"))
        except Exception:
            return fallback
        # 读 spec
        color = None
        if project_spec_path and Path(project_spec_path).exists():
            try:
                spec = json.loads(Path(project_spec_path).read_text("utf-8"))
                color = spec.get("genre", {}).get("narrative_tone", {}).get("color")
            except Exception:
                pass
        if not color or color == "未识别":
            return templates.get("_fallback", fallback)
        return templates.get(color, templates.get("_fallback", fallback))

    # ── 8. 情绪空镜率检查（按主技法调整阈值）
    def check_empty_shot_ratio(self, parser: EpisodeParser) -> list[dict]:
        """空镜数/总镜数 >= 阈值。阈值由本集主技法决定。
        情绪段落化：≥20%（保留默认，同时与老剧集兼容）
        场景递进：≥20%
        能力展示：≥15%（节奏紧，不留太多白）
        反转堆叠：≥30%（需要高密度的留白）
        空镜标记：(空镜) 或 '空镜' 出现在▲行
        """
        issues = []
        total = len(parser.shot_lines)
        if total == 0:
            return issues
        empty_shots = 0
        for line in parser.shot_lines:
            if "空镜" in line or "B-roll" in line or line.strip().startswith("▲（空镜）"):
                empty_shots += 1
        ratio = empty_shots / total

        # 从设计文件读主技法（检查器可以接 --design 参数，但这里从 scene_blocks 推断）
        # 0x2-简单方案：从剧本头部 "主技法:" 标记里读
        technique = "情绪段落化"  # 默认
        try:
            import re as _re
            for blk in parser.get_scene_blocks():
                m = _re.search(r"主技法[:：]\s*(\S+)", blk)
                if m:
                    technique = m.group(1).strip()
                    break
        except Exception:
            pass

        TECHNIQUE_RATIO = {
            "情绪段落化": 0.20,
            "场景递进": 0.20,
            "能力展示": 0.15,
            "反转堆叠": 0.30,
            "混合": 0.20,    # 混合技法的空镜率取常见技法的中值
        }
        threshold = TECHNIQUE_RATIO.get(technique, 0.20)
        if ratio < threshold:
            issues.append({
                "violation": "空镜率不足",
                "detail": f"空镜 {empty_shots}/{total} = {ratio:.0%}，目标 ≥{threshold:.0%}（主技法={technique}）。空镜定义：标有(空镜)的镜头"
            })
        return issues

    # ── 9. 段内镜头密度检查（100字最多5镜）
    def check_segment_density(self, parser: EpisodeParser) -> list[dict]:
        """检查段内镜头密度。每段剧情（以场景分隔+空行分隔的段落）内，字数/镜数 <= 20"""
        issues = []
        # 用场景块分割
        blocks = parser.get_scene_blocks()
        for block in blocks:
            text = block["text"]
            scene = block["scene"]
            lines = text.split("\n")
            shot_lines_in_block = [l for l in lines if l.strip().startswith("▲") or l.strip().startswith("▲")]
            shot_count = len(shot_lines_in_block)
            # 计算字数（不含镜头标记）
            char_count = 0
            for sl in shot_lines_in_block:
                clean = re.sub(r"^[▲▽]+", "", sl).strip()
                char_count += len(clean)
            if char_count > 0 and shot_count > 0:
                density = char_count / shot_count
                if density < 15 and shot_count > 5:
                    issues.append({
                        "violation": "段内镜头过碎",
                        "detail": f"场景{scene['num']} {scene['title']}: {char_count}字/{shot_count}镜 = {density:.0f}字/镜，低于15字/镜建议阈值"
                    })
        return issues

    # ── 10. 道具文字渲染检查 ──
    def check_prop_text_render(self, parser: EpisodeParser) -> list[dict]:
        """标记涉及小文字的▲行，建议使用视觉替代或场景语境"""
        issues = []
        text_keywords = ["工牌", "短信", "屏幕", "姓名", "职位", "手机显示", "锁屏"]
        alternative_keywords = ["颜色", "形状", "材质", "卡套", "袋", "套", "壳", "照片", "指尖", "手掌"]

        for i, line in enumerate(parser.shot_lines):
            clean = parser.get_stripped_at(i)
            has_text = any(kw in clean for kw in text_keywords)
            has_alternative = any(kw in clean for kw in alternative_keywords)
            if has_text and not has_alternative:
                issues.append({
                    "line": parser.shot_to_line[i] + 1,
                    "text": clean[:60],
                    "violation": "道具文字渲染：建议用视觉属性（颜色/形状/材质）替代小文字",
                })
        return issues

    # ── 11. 复杂场景简化检查（单镜头物体数）──
    def check_scene_simplification(self, parser: EpisodeParser) -> list[dict]:
        """标记▲行中包含多个列举名词的镜头（暗示物体超3个）"""
        issues = []
        object_markers = r"[，,、]|{2,}"
        for i, line in enumerate(parser.shot_lines):
            clean = parser.get_stripped_at(i)
            # 数逗号/空格分隔的名词组数量
            chunks = [c.strip() for c in re.split(r"[，,、，]", clean) if c.strip()]
            # 只看有物体特征的分块数量
            obj_hints = sum(1 for c in chunks if any(kw in c for kw in ["桌", "文件", "杯", "笔", "书", "电脑", "纸", "卡", "包", "灯", "机", "盒"]))
            if obj_hints > 3 and len(clean) < 100:
                issues.append({
                    "line": parser.shot_to_line[i] + 1,
                    "text": clean[:60],
                    "violation": f"单镜物体数过多（约{obj_hints}个物体提示），建议≤3",
                })
        return issues

    def check_ai_feasibility(self, parser: EpisodeParser) -> list[dict]:
        results = []

        for i, line in enumerate(parser.shot_lines):
            clean_text = parser.get_stripped_at(i)

            # 跳过编辑标记
            skip = False
            for prefix in self.skip_prefixes:
                if clean_text.startswith(prefix):
                    skip = True
                    break
            if skip:
                results.append({
                    "line": parser.shot_to_line[i] + 1,
                    "scene": parser.shot_context[i]["scene_num"],
                    "text": clean_text[:50],
                    "level": "✅",
                    "forbidden": [],
                    "warning": [],
                })
                continue

            # 提取景别
            shot_type = self._extract_shot_type(clean_text)

            forbidden = []
            warning = []

            # dangerous检查（非绝对禁止，CU/ECU中可接受）
            for cat, info in self._dangerous_compiled.items():
                for pat in info["patterns"]:
                    if pat.search(clean_text):
                        required_types = info["required_shot_types"]
                        if required_types and shot_type in required_types:
                            # CU/ECU特写中展示dangerous内容可接受
                            warning.append(f"{cat}(CU特写,可接受)")
                        else:
                            # 宽景别中触发dangerous → warning（非禁止）
                            mitigation = self._shot_type_mitigations.get(cat, {})
                            if mitigation and shot_type in mitigation.get("when_shot_types", []):
                                warning.append(f"{cat}(宽景别,降为⚠️)")
                            else:
                                warning.append(f"{cat}(非CU,建议特写)")
                        break

            # ⚠️检查 + 景别缓解
            for cat, patterns in self._warning_compiled.items():
                for pat in patterns:
                    if pat.search(clean_text):
                        mitigation = self._shot_type_mitigations.get(cat, {})
                        if mitigation and shot_type in mitigation.get("when_shot_types", []):
                            # 近全/全景的手部动作直接跳过（看不见）
                            pass
                        else:
                            warning.append(cat)
                        break

            # 跳过对话/OS/VO行（即使含有手部等词也不报）
            if re.match(r"^[\u4e00-\u9fa5]{1,6}(?:[（(][^）)]*[）)])?[：:]", clean_text):
                level = "✅"
            else:
                # dangerous不再产生❌，全部降为⚠️或✅
                if warning:
                    level = "⚠️"
                else:
                    level = "✅"

            results.append({
                "line": parser.shot_to_line[i] + 1,
                "scene": parser.shot_context[i]["scene_num"],
                "shot_type": shot_type,
                "text": clean_text[:50],
                "level": level,
                "forbidden": forbidden,
                "warning": warning,
            })

        return results

    # ── 7. 非视觉内容检查（新增） ──
    def check_non_visual(self, parser: EpisodeParser) -> list[dict]:
        """检测无法转换为画面的非视觉叙事内容：内心独白、时间跳跃、抽象感叹"""
        if not self._non_visual_compiled:
            return []

        issues = []
        for i, line in enumerate(parser.shot_lines):
            clean_text = parser.get_stripped_at(i)

            # 跳过对白行、空镜（空镜本身就是静默画面）
            if re.match(r"^[\u4e00-\u9fa5]{2,4}[（(]", clean_text):
                continue
            shot_type = self._extract_shot_type(clean_text)
            if shot_type == "空镜":
                continue

            for cat, patterns in self._non_visual_compiled.items():
                for pat in patterns:
                    m = pat.search(clean_text)
                    if m:
                        issues.append({
                            "line": parser.shot_to_line[i] + 1,
                            "scene": parser.shot_context[i]["scene_num"],
                            "text": clean_text[:60],
                            "category": cat,
                            "matched": m.group(),
                            "level": "❌",
                        })
                        break  # 每行每个类别报一次
        return issues


# ══════════════════════════════════════════════
# 降级引擎（从约束文件读取模式）
# ══════════════════════════════════════════════

class FixEngine:
    def __init__(self, constraints: ConstraintLoader):
        fix_data = constraints.get_auto_fix()
        self.forbidden_rewrites = []
        for entry in fix_data.get("forbidden_rewrites", []):
            if entry.get("pattern") and entry.get("replacement") is not None:
                try:
                    self.forbidden_rewrites.append((re.compile(entry["pattern"]), entry["replacement"]))
                except re.error:
                    pass

        self.hand_downgrades = []
        for entry in fix_data.get("hand_downgrades", []):
            if entry.get("pattern") and entry.get("replacement") is not None:
                try:
                    self.hand_downgrades.append((re.compile(entry["pattern"]), entry["replacement"]))
                except re.error:
                    pass

        self.stats = {"forbidden_fixed": 0, "hand_downgraded": 0}

    def fix_line(self, text: str, violations: dict) -> str:
        clean = re.sub(r"^[▲▽]+\s*", "", text).strip()
        original = clean

        # 1. ❌级优先替换
        for pattern, replacement in self.forbidden_rewrites:
            if pattern.search(clean):
                clean = pattern.sub(replacement, clean)
                if clean != original:
                    self.stats["forbidden_fixed"] += 1

        # 2. ⚠️手部+小物体降级
        has_hand_or_obj = any("手部" in w or "小物体" in w for w in violations.get("warning", []))
        if has_hand_or_obj:
            for pattern, replacement in self.hand_downgrades:
                if pattern.search(clean):
                    clean = pattern.sub(replacement, clean)
                    if clean != original:
                        self.stats["hand_downgraded"] += 1

        # 去重空格
        clean = re.sub(r"\s{2,}", " ", clean).strip()
        clean = re.sub(r"[—\-–—]{2,}", "——", clean)
        clean = re.sub(r"[。，,]+$", "", clean)

        changed = clean != original
        return clean, changed

    def fix_episode(self, parser: EpisodeParser, ai_results: list[dict]) -> tuple[list[str], list[str]]:
        fixed_lines = []
        fix_log = []

        for i, r in enumerate(ai_results):
            if r["level"] == "✅":
                fixed_lines.append(parser.shot_lines[i])
                continue

            fixed_text, changed = self.fix_line(parser.shot_lines[i], r)

            if changed:
                prefix = re.match(r"^([▲▽]+\s*)", parser.shot_lines[i])
                p = prefix.group(1) if prefix else "▲"
                new_line = f"{p}{fixed_text}"
                fixed_lines.append(new_line)
                fix_log.append(f"  L{r['line']} [{r['level']}] {r['text'][:40]} → {fixed_text[:40]}")
            else:
                fixed_lines.append(parser.shot_lines[i])

        return fixed_lines, fix_log


# ══════════════════════════════════════════════
# 报告生成
# ══════════════════════════════════════════════

class ReportBuilder:
    """生成统一报告"""

    @staticmethod
    def build(
        filepath: str,
        parser: EpisodeParser,
        pronoun_issues: list[dict],
        scene_issues: list[dict],
        hook_issues: list[dict],
        struct_issues: list[dict],
        paywall_issues: list[dict],
        ai_results: list[dict],
        design: dict | None,
        logline_issues: list[dict] | None = None,
        ratio_issues: list[dict] | None = None,
        density_issues: list[dict] | None = None,
        prop_text_issues: list[dict] | None = None,
        scene_simp_issues: list[dict] | None = None,
        non_visual_issues: list[dict] | None = None,
        tone_issues: list[dict] | None = None,
    ) -> str:
        ep_name = Path(filepath).stem
        total = len(parser.shot_lines)
        logline_issues = logline_issues or []
        ratio_issues = ratio_issues or []
        density_issues = density_issues or []
        non_visual_issues = non_visual_issues or []
        tone_issues = tone_issues or []
        total_issues = (
            len(pronoun_issues)
            + len(scene_issues)
            + len(hook_issues)
            + len(struct_issues)
            + len(paywall_issues)
            + len(logline_issues)
            + len(ratio_issues)
            + len(density_issues)
            + len(prop_text_issues)
            + len(scene_simp_issues)
            + len(non_visual_issues)
            + len(tone_issues)
        )
        ai_forbidden = [r for r in ai_results if r["level"] == "❌"]
        ai_warnings = [r for r in ai_results if r["level"] == "⚠️"]
        ai_safe = [r for r in ai_results if r["level"] == "✅"]
        feasibility = int(len(ai_safe) / max(total, 1) * 100)

        lines = [
            "═" * 55,
            f"  {ep_name} — 全量校验报告",
            "═" * 55,
            "",
        ]

        # 元数据
        if design:
            lines.append(f"  设计标题: {design.get('title', '?')}")
        lines.append(f"  总镜: {total}  |  场景: {len(parser.scenes)}")
        lines.append("")

        # 0. 付费集判定
        pw_info = [p for p in paywall_issues if p["violation"] == "付费集（自动识别）"]
        pw_err = [p for p in paywall_issues if p["violation"] != "付费集（自动识别）"]
        if pw_info:
            lines.append(f"  [1/11] 付费集判定: \U0001f4b0 是")
            for p in pw_info:
                lines.append(f"    {p['detail']}")
            for p in pw_err:
                lines.append(f"    \u274c {p['violation']}: {p['detail']}")
        else:
            lines.append(f"  [1/11] 付费集判定: \U0001f4b1 否（免费集）")
        lines.append("")

        # 1. 代词
        lines.append(f"  [2/11] 代词规则: {'✅' if not pronoun_issues else '❌ 共' + str(len(pronoun_issues)) + '处'}")
        for p in pronoun_issues:
            lines.append(f"    L{p['line']} {p['violation']}: {p['text']}")
        lines.append("")

        # 2. 场景数
        scene_status = "✅"
        for s in scene_issues:
            if "超限" in s["violation"]:
                scene_status = "❌"
        lines.append(f"  [3/11] 场景约束: {scene_status}")
        for s in scene_issues:
            lines.append(f"    {s['violation']}: {s['detail']}")
        lines.append("")

        # 3. 钩子
        lines.append(f"  [4/11] 结尾钩子: {'✅' if not hook_issues else '⚠️'}")
        for h in hook_issues:
            lines.append(f"    {h['violation']}: {h['detail']}")
        lines.append("")

        # 4. 结构
        lines.append(f"  [5/11] 结构规则: {'✅' if not struct_issues else '⚠️ 共' + str(len(struct_issues)) + '处'}")
        for s in struct_issues:
            lines.append(f"    {s['violation']}: {s['detail']}")
        lines.append("")

        # 5. AI可行性
        if ai_forbidden:
            ai_status = f"❌ {len(ai_forbidden)}处禁止动作"
        else:
            ai_status = "✅"
        lines.append(f"  [6/12] AI可行性: {ai_status} ({feasibility}%)")
        lines.append(f"    ✅安全: {len(ai_safe)}  ⚠️需拆解: {len(ai_warnings)}  ❌不可行: {len(ai_forbidden)}")

        if ai_forbidden:
            lines.append("")
            lines.append("  ❌ 门禁不通过:")
            for r in ai_forbidden:
                lines.append(f"    L{r['line']} [场{r['scene']}] {r['text']}")
                for cat in r["forbidden"]:
                    lines.append(f"      → 禁区: {cat}")

        if ai_warnings:
            # 按类别汇总
            cat_counts = {}
            for r in ai_warnings:
                for w in r["warning"]:
                    cat_counts[w] = cat_counts.get(w, 0) + 1
            lines.append("")
            lines.append("  ⚠️ 需拆解（按类别）:")
            for cat, cnt in sorted(cat_counts.items(), key=lambda x: -x[1]):
                lines.append(f"    [{cat}] {cnt}处")
        lines.append("")

        # 7. 非视觉内容检查（新增）
        non_vis_status = "✅"
        nv_cats = {}
        for nv in non_visual_issues:
            cat = nv.get('category','未知')
            nv_cats[cat] = nv_cats.get(cat, 0) + 1
        if non_visual_issues:
            if any(n['level']=='❌' for n in non_visual_issues):
                non_vis_status = f"❌ 共{len(non_visual_issues)}处"
            else:
                non_vis_status = f"⚠️ 共{len(non_visual_issues)}处"
        lines.append(f"  [7/12] 非视觉内容: {non_vis_status}")
        lines.append(f"    非画面叙事内容检测——内心独白/心理活动/时间跳跃/抽象感叹")
        if non_visual_issues:
            lines.append("")
            lines.append("  ❌ 非视觉内容——无法直接拍成镜头:")
            # 按类别分组
            for cat, cnt in sorted(nv_cats.items(), key=lambda x: -x[1]):
                cat_issues = [n for n in non_visual_issues if n.get('category')==cat]
                if cat_issues:
                    lines.append(f"    [{cat}] {cnt}处:")
                    for nv in cat_issues[:5]:
                        lines.append(f"      L{nv['line']} [场{nv['scene']}] 「{nv['matched']}」{nv['text'][:50]}")
                    if len(cat_issues) > 5:
                        lines.append(f"      ...还有{len(cat_issues)-5}处")
        lines.append("")

        # 8. 一句话梗概
        lines.append(f"  [8/12] 一句话梗概: {'✅' if not logline_issues else '❌'}")
        for li in logline_issues:
            lines.append(f"    ❌ {li['violation']}: {li['detail']}")
        lines.append("")

        # 8b. 调性门禁（C 通道）
        if tone_issues:
            lines.append(f"  [8b/12] 调性门禁: {'⚠️' if all(i.get('level') == 'warn' for i in tone_issues) else '❌'}")
            for ti in tone_issues:
                mark = '⚠️' if ti.get('level') == 'warn' else '❌'
                lines.append(f"    {mark} {ti['violation']}: {ti['detail']}")
            lines.append("")

        # 9. 情绪空镜率
        lines.append(f"  [9/12] 情绪空镜率(≥20%): {'✅' if not ratio_issues else '⚠️'}")
        for ri in ratio_issues:
            lines.append(f"    {ri['detail']}")
        lines.append("")

        # 10. 段内镜头密度
        lines.append(f"  [10/12] 段内镜头密度: {'✅' if not density_issues else '⚠️ 共' + str(len(density_issues)) + '处'}")
        for di in density_issues:
            lines.append(f"    {di['violation']}: {di['detail']}")
        lines.append("")

        # 11. 道具文字渲染
        prop_text_issues = prop_text_issues or []
        lines.append(f"  [11/12] 道具文字渲染: {'✅' if not prop_text_issues else '⚠️ 共' + str(len(prop_text_issues)) + '处'}")
        for pt in prop_text_issues:
            lines.append(f"    L{pt['line']} {pt['violation']}: {pt['text']}")
        lines.append("")

        # 12. 场景简化
        scene_simp_issues = scene_simp_issues or []
        lines.append(f"  [12/12] 场景简化-物体数: {'✅' if not scene_simp_issues else '⚠️ 共' + str(len(scene_simp_issues)) + '处'}")
        for ss in scene_simp_issues:
            lines.append(f"    L{ss['line']} {ss['violation']}: {ss['text']}")
        lines.append("")

        # 总结
        all_fail = len(pronoun_issues) > 0
        for s in scene_issues:
            if "超限" in s["violation"]:
                all_fail = True
        all_fail = all_fail or len(ai_forbidden) > 0
        all_fail = all_fail or len(logline_issues) > 0
        all_fail = all_fail or len(non_visual_issues) > 0

        if all_fail:
            lines.append("  ▶ 结论: ❌ 不通过 — 存在必须修复的问题")
        elif len(struct_issues) > 0 or len(hook_issues) > 0 or len(ratio_issues) > 0 or len(density_issues) > 0 or len(tone_issues) > 0:
            lines.append("  ▶ 结论: ⚠️ 通过，但建议调整")
        else:
            lines.append("  ▶ 结论: ✅ 全部通过")

        lines.append("")
        lines.append("═" * 55)
        return "\n".join(lines)


# ══════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════

def extract_ep_num(filepath: str | Path) -> int | None:
    m = re.search(r"第(\d+)集", str(filepath))
    return int(m.group(1)) if m else None


def run_check(filepath: Path, args):
    ep_num = extract_ep_num(filepath)
    design = load_design(ep_num, args.design_dir) if ep_num else None

    # 加载约束
    constraints = ConstraintLoader(args.rules)
    parser = EpisodeParser(filepath)

    # 初始化校验引擎
    engine = CheckerEngine(constraints)

    # 逐一校验
    pronoun_issues = engine.check_pronouns(parser)
    scene_issues = engine.check_scene_count(parser, design)
    hook_issues = engine.check_hook(parser, design)
    struct_issues = engine.check_structure(parser, design)
    paywall_issues = engine.check_paywall_status(parser, design)
    ai_results = engine.check_ai_feasibility(parser)
    non_visual_issues = engine.check_non_visual(parser)

    # 新增检查项
    project_spec_path = Path(args.design_dir).parent / "ctl" / "project_spec.json" if args.design_dir else None
    logline_issues = engine.check_logline(str(project_spec_path)) if project_spec_path else []
    ratio_issues = engine.check_empty_shot_ratio(parser)
    density_issues = engine.check_segment_density(parser)
    prop_text_issues = engine.check_prop_text_render(parser)
    scene_simp_issues = engine.check_scene_simplification(parser)
    # 调性门禁（C 通道一致性检查）
    tone_issues = engine.check_narrative_tone(str(project_spec_path)) if project_spec_path else []

    # 生成报告
    report = ReportBuilder.build(
        str(filepath), parser,
        pronoun_issues, scene_issues, hook_issues, struct_issues,
        paywall_issues, ai_results, design,
        logline_issues=logline_issues,
        ratio_issues=ratio_issues,
        density_issues=density_issues,
        prop_text_issues=prop_text_issues,
        scene_simp_issues=scene_simp_issues,
        non_visual_issues=non_visual_issues,
        tone_issues=tone_issues,
    )
    print(report)

    # 自动降级
    if args.auto_fix:
        fixer = FixEngine(constraints)
        fixed_lines, fix_log = fixer.fix_episode(parser, ai_results)

        # 写回原文件
        src_lines = parser.text.split("\n")
        shot_idx = 0
        out_lines = []
        for j, line in enumerate(src_lines):
            stripped = line.strip()
            if stripped.startswith("▲") or stripped.startswith("\u25b2"):
                if shot_idx < len(fixed_lines):
                    out_lines.append(fixed_lines[shot_idx])
                    shot_idx += 1
                else:
                    out_lines.append(line)
            else:
                out_lines.append(line)

        Path(filepath).write_text("\n".join(out_lines), encoding="utf-8")

        total_fixed = fixer.stats["forbidden_fixed"] + fixer.stats["hand_downgraded"]
        print(f"\n  [自动降级] ❌修复{fixer.stats['forbidden_fixed']}处, ⚠️降级{fixer.stats['hand_downgraded']}处, 合计{total_fixed}处\n")

    return pronoun_issues, scene_issues, hook_issues, struct_issues, paywall_issues, ai_results


def _write_llm_review_queue(filepath: Path, args):
    """LLM 辅助审查：重跑校验，收集所有 ⚠️ 项及上下文，写入 _llm_review_queue.json。
    Agent 读取此文件后逐项做深度 LLM 判断，将结论写回 _llm_review_result.json。"""
    ep_num = extract_ep_num(filepath)
    design = load_design(ep_num, args.design_dir) if ep_num else None
    constraints = ConstraintLoader(args.rules)
    parser = EpisodeParser(filepath)
    engine = CheckerEngine(constraints)

    queue_items = []

    # ── AI 可行性 ⚠️ 项 ──
    ai_results = engine.check_ai_feasibility(parser)
    for r in ai_results:
        if r.get("level") == "⚠️":
            line_num = r.get("line", 0)
            queue_items.append({
                "category": "ai_feasibility",
                "line": line_num,
                "shot_type": r.get("shot_type", ""),
                "text": parser.text.split("\n")[min(line_num - 1, len(parser.text.split("\n")) - 1)] if 0 < line_num <= len(parser.text.split("\n")) else r.get("text", ""),
                "warnings": r.get("warning", []),
                "context_before": _get_context_lines(parser.text, line_num, before=2, after=0),
                "context_after": _get_context_lines(parser.text, line_num, before=0, after=2),
                "question": "该镜头的动作描述在 AI 生成能力范围内吗？是否有比正则误判的可能？",
            })

    # ── 非视觉 ⚠️ 项（感觉/觉得/上辈子）──
    non_visual = engine.check_non_visual(parser)
    for r in non_visual:
        line_num = r.get("line", 0)
        queue_items.append({
            "category": "non_visual",
            "line": line_num,
            "text": parser.text.split("\n")[min(line_num - 1, len(parser.text.split("\n")) - 1)] if 0 < line_num <= len(parser.text.split("\n")) else r.get("text", ""),
            "violation": r.get("violation", ""),
            "detail": r.get("detail", ""),
            "context_before": _get_context_lines(parser.text, line_num, before=1, after=0),
            "context_after": _get_context_lines(parser.text, line_num, before=0, after=1),
            "question": "这段文本真的是纯心理活动/抽象叙事吗？还是有可视觉化的外层动作？直接删除会伤剧情，静态替代能不能过关？",
        })

    # ── 代词 ⚠️ 项 ──
    pronoun_issues = engine.check_pronouns(parser)
    for r in pronoun_issues:
        line_num = r.get("line", 0)
        queue_items.append({
            "category": "pronoun",
            "line": line_num,
            "text": parser.text.split("\n")[min(line_num - 1, len(parser.text.split("\n")) - 1)] if 0 < line_num <= len(parser.text.split("\n")) else r.get("text", ""),
            "violation": r.get("violation", ""),
            "context_before": _get_context_lines(parser.text, line_num, before=2, after=0),
            "context_after": _get_context_lines(parser.text, line_num, before=0, after=2),
            "question": "代词是否确实指向错误的角色？单角色场景豁免？对白行豁免？最近角色延续？",
        })

    if not queue_items:
        print("\n  [LLM辅助] 无 ⚠️/❌ 项需要深度审查。")
        return

    # 写入队列
    output = {
        "_meta": {
            "purpose": "LLM 辅助审查队列。Agent 逐项读上下文做深度判断，结果写回同目录 _llm_review_result.json",
            "total_items": len(queue_items),
            "instructions": "每个 item 阅读 context_before + text + context_after 三段上下文，回答 question 字段的问题。判断结果写：pass(误报，放过)/fix(需修改，给出具体改法)/review(不确定，标记人工)。"
        },
        "items": queue_items,
    }

    queue_path = filepath.parent / f"{filepath.stem}_llm_review_queue.json"
    queue_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n  [LLM辅助] 审查队列已生成: {queue_path}")
    print(f"  [LLM辅助] 共 {len(queue_items)} 项待深度判断。请 Agent 读取此文件逐项审查。")


def _get_context_lines(text: str, line_num: int, before: int = 0, after: int = 0) -> list[str]:
    """获取指定行号前后的上下文行"""
    lines = text.split("\n")
    result = []
    for offset in range(-before, after + 1):
        if offset == 0:
            continue
        idx = line_num - 1 + offset
        if 0 <= idx < len(lines):
            result.append(lines[idx].strip())
    return result


def main():
    parser = argparse.ArgumentParser(description="统一校验器 — 剧本全量检查")
    parser.add_argument("target", help="剧本文件或目录")
    parser.add_argument("--rules", help="约束数据文件路径（默认 episode_constraints.json）")
    parser.add_argument("--design-dir", help="设计文件目录路径")
    parser.add_argument("--auto-fix", action="store_true", help="自动降级AI可行性问题")
    parser.add_argument("--scan", action="store_true", help="扫描目录下所有脚本")
    parser.add_argument("--llm-assist", action="store_true", help="生成 LLM 辅助审查队列 JSON，供 Agent 对 ⚠️ 项做深度判断")
    args = parser.parse_args()

    target = Path(args.target)

    if args.scan and target.is_dir():
        scripts = sorted([
            f for f in target.glob("第*.md")
            if "降级日志" not in f.stem and "_sanitized" not in f.stem
        ])
        if not scripts:
            print(f"[WARN] 未在 {target} 找到剧本文件")
            return
        for sf in scripts:
            run_check(sf, args)
        return

    if target.is_file():
        run_check(target, args)
        if args.llm_assist:
            _write_llm_review_queue(target, args)
    else:
        print(f"[ERROR] 文件不存在: {target}")
        sys.exit(1)


if __name__ == "__main__":
    main()
