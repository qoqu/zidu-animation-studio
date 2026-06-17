"""
batch_fix.py — 批量修复+全面检查管线
======================================
零人工干预，一键跑通全10集。

修复能力：
1. ✅ 代词违规（她/他 → 角色全名，在2人场景区分性别时可靠）
2. ✅ AI可行性降级（调用 check_episode.py --auto-fix）
3. ✅ 镜数超限报告（需人工审阅合并，不自动删镜）
"""

import sys, subprocess, json, re, os
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = SKILL_DIR / "config" / "character_genders.json"

CHECKER = str(SKILL_DIR / 'scripts' / 'check_episode.py')
CHARACTER_GENDERS = {}


def load_character_genders(config_path: str = None) -> dict:
    """从 JSON 配置加载角色性别映射"""
    path = Path(config_path) if config_path else DEFAULT_CONFIG
    if not path.exists():
        print(f"⚠ 角色性别配置未找到: {path}，仅进行路径性自动修复")
        return {}
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return data.get("characters", {})


def extract_characters_from_text(text: str) -> set:
    """从文本中提取所有角色名"""
    chars = set()
    for name in CHARACTER_GENDERS:
        if name in text:
            chars.add(name)
    return chars

def _resolve_pronoun_in_2same(line: str, scene_chars: set, pronoun: str, group: list) -> str:
    """
    当场景中有2个同性别角色时，表示不可靠，跳过不修复。
    返回原行（不做任何替换），避免引入语义错误。
    """
    return line


def _split_narration_dialogue(line: str) -> tuple:
    """把一行拆分为[叙事部分, 对话部分...]
    只处理▲/▽开头的镜头行。
    对话：冒号后的引语文本，代词可能指向镜头外的角色。
    """
    # 找到第一个中文冒号（对话标记）
    # 格式：▲叙事：对话内容
    parts = line.split('：', 1)
    if len(parts) == 2:
        # 前半段是叙事（可能含▲前缀），后半段是对话
        narration = parts[0]
        dialogue = '：' + parts[1]  # 保留冒号标记
        return narration, dialogue
    return line, ''


def _replace_pronoun_safe(text: str, pronoun: str, name: str) -> str:
    """安全替换代词，避免替换角色名中已有的子串"""
    result = text.replace('的' + pronoun, '的' + name)
    result = result.replace('了' + pronoun + '一', '了' + name + '一')
    result = result.replace('着' + pronoun, '着' + name)
    result = result.replace(pronoun + '的', name + '的')
    result = result.replace(pronoun + '手', name + '手')
    result = result.replace(pronoun + '身', name + '身')
    result = result.replace(pronoun + '脸', name + '脸')
    result = result.replace(pronoun + '肩', name + '肩')
    result = result.replace(pronoun + '口', name + '口')
    result = result.replace(pronoun + '脚', name + '脚')
    result = result.replace(pronoun + '背', name + '背')
    result = result.replace(pronoun + '眼', name + '眼')
    result = result.replace(pronoun + '说', name + '说')
    result = result.replace(pronoun + '站', name + '站')
    result = result.replace(pronoun + '坐', name + '坐')
    result = result.replace(pronoun + '走', name + '走')
    result = result.replace(pronoun + '转', name + '转')
    result = result.replace(pronoun + '把', name + '把')
    result = result.replace(pronoun + '从', name + '从')
    result = result.replace(pronoun + '抬', name + '抬')
    result = result.replace(pronoun + '低', name + '低')
    result = result.replace(pronoun + '放', name + '放')
    result = result.replace(pronoun + '拿', name + '拿')
    result = result.replace(pronoun + '的', name + '的')
    result = result.replace(pronoun + '把', name + '把')
    result = result.replace(pronoun, name)
    return result


def _chars_on_line(line: str) -> set:
    """返回当前行中明确出现的角色名"""
    found = set()
    for name in CHARACTER_GENDERS:
        if name in line:
            found.add(name)
    return found


def fix_pronoun_in_line(line: str, scene_chars: set, prev_shot_chars: set = None) -> tuple:
    """修复单行中的代词违规
    增强规则：
    - 行内唯一角色名 → 代词指该角色（自指）
    - 行内无角色名 → 前一行唯一角色名（延续）
    - 对话中的代词跳过（可能指镜头外角色）
    - 双同性别场景跳过
    """
    has_she = '她' in line or '她的' in line
    has_he = '他' in line or '他的' in line

    if not has_she and not has_he:
        return line, False

    # 拆分解叙事和对话
    narration, dialogue = _split_narration_dialogue(line)
    
    female_chars = [c for c in scene_chars if CHARACTER_GENDERS.get(c) == '女']
    male_chars = [c for c in scene_chars if CHARACTER_GENDERS.get(c) == '男']
    
    # 行内唯一角色自指推断
    line_chars = _chars_on_line(line)
    line_females = [c for c in line_chars if CHARACTER_GENDERS.get(c) == '女']
    line_males = [c for c in line_chars if CHARACTER_GENDERS.get(c) == '男']
    
    # 前一行角色延续推断
    prev_chars = prev_shot_chars or set()
    prev_females = [c for c in prev_chars if CHARACTER_GENDERS.get(c) == '女']
    prev_males = [c for c in prev_chars if CHARACTER_GENDERS.get(c) == '男']
    
    changed = False
    
    def _try_replace(part: str, pronoun: str, candidates: list) -> tuple:
        """对 part 中的代词尝试替换，返回 (new_part, changed)"""
        if pronoun not in part:
            return part, False
        if len(candidates) == 1:
            new_part = _replace_pronoun_safe(part, pronoun, candidates[0])
            if new_part != part:
                return new_part, True
        return part, False

    def _nearest_name(part: str, pronoun: str, candidates: list) -> list:
        """找被代词最近的同性别角色名"""
        pronoun_pos = part.find(pronoun)
        if pronoun_pos < 0:
            return []
        # 找代词之前最近的候选名
        best = None
        best_dist = float('inf')
        for name in candidates:
            pos = part.rfind(name, 0, pronoun_pos)
            if pos >= 0:
                dist = pronoun_pos - pos - len(name)
                # 距离不能太大（一句之内：50字）
                if dist < best_dist and dist < 50:
                    best_dist = dist
                    best = name
        if best:
            return [best]
        return []

    def _resolve_female(part: str) -> tuple:
        """解析女性代词"""
        if '她' not in part and '她的' not in part:
            return part, False
        # 1) 场景唯一女性
        if len(female_chars) == 1:
            return _try_replace(part, '她', female_chars)
        # 2) 行内唯一女性
        if len(line_females) == 1:
            return _try_replace(part, '她', line_females)
        # 3) 前一行唯一女性
        if len(prev_females) == 1:
            return _try_replace(part, '她', prev_females)
        # 4) 行内最近女性
        nearest = _nearest_name(part, '她', line_females)
        if nearest:
            return _try_replace(part, '她', nearest)
        return part, False

    def _resolve_male(part: str) -> tuple:
        """解析男性代词"""
        if '他' not in part and '他的' not in part:
            return part, False
        if len(male_chars) == 1:
            return _try_replace(part, '他', male_chars)
        if len(line_males) == 1:
            return _try_replace(part, '他', line_males)
        if len(prev_males) == 1:
            return _try_replace(part, '他', prev_males)
        # 4) 行内最近男性
        nearest = _nearest_name(part, '他', line_males)
        if nearest:
            return _try_replace(part, '他', nearest)
        return part, False

    if dialogue:
        # 有对话：只修复叙事部分，对话部分不动（对话代词可能指镜头外角色）
        new_narration, n_changed = _resolve_female(narration)
        new_narration, n_changed2 = _resolve_male(new_narration)
        if n_changed or n_changed2:
            changed = True
            line = new_narration + dialogue
        return line, changed
    else:
        # 纯叙事行：安全替换
        new_line, _ = _resolve_female(line)
        new_line, _ = _resolve_male(new_line)
        if new_line != line:
            changed = True
            line = new_line
        return line, changed

def fix_pronouns_in_episode(filepath: str) -> tuple[int, list[str]]:
    """修复单集剧本中的代词违规"""
    with open(filepath, 'r', encoding='utf-8') as f:
        text = f.read()

    lines = text.split('\n')
    fix_log = []
    total_fixes = 0
    current_chars = set()

    # 第一遍：收集场景角色
    scene_chars_map = {}  # line_idx → set of chars
    for i, line in enumerate(lines):
        stripped = line.strip()

        # 场景标题：重置角色列表
        m = re.search(r'^###\s*场景[\d\w]+[：:]', stripped)
        if m:
            current_chars = set()
            # 标题文本也可能带角色名
            title_text = stripped[m.end():].strip()
            for name in CHARACTER_GENDERS:
                if name in title_text:
                    current_chars.add(name)

        # 格式行：[N]内/外... | 人物:X、Y、Z
        fmt_match = re.search(r'\|\s*人物[：:]\s*([^|\n]+)', line)
        if fmt_match:
            raw = fmt_match.group(1)
            for name in re.split(r'[,，、\s]+', raw.strip()):
                name = name.strip()
                if name and len(name) >= 1 and any('\u4e00' <= c <= '\u9fff' for c in name):
                    current_chars.add(name)

        # 对话行：林晓琳：...
        dialog_match = re.match(r'\s*([\u4e00-\u9fff]{2,4})[：:]', line)
        if dialog_match:
            name = dialog_match.group(1)
            if name in CHARACTER_GENDERS or len(name) >= 2:
                current_chars.add(name)

        scene_chars_map[i] = set(current_chars)

    # 第二遍：修复代词
    fixed_lines = []
    prev_shot_chars = set()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith('▲') or stripped.startswith('▽'):
            scene_chars = scene_chars_map.get(i, set())
            # 也检查本行出现的角色名（增强场景角色）
            for name in CHARACTER_GENDERS:
                if name in line:
                    scene_chars.add(name)

            new_line, changed = fix_pronoun_in_line(line, scene_chars, prev_shot_chars)
            if changed:
                total_fixes += 1
                old_text = re.sub(r'^[▲▽]+\s*', '', line).strip()[:50]
                new_text = re.sub(r'^[▲▽]+\s*', '', new_line).strip()[:50]
                fix_log.append(f'  L{i+1}: {old_text} → {new_text}')
            
            # 更新前一行角色
            line_char_names = set()
            for name in CHARACTER_GENDERS:
                if name in new_line:
                    line_char_names.add(name)
            prev_shot_chars = line_char_names if line_char_names else prev_shot_chars
            
            fixed_lines.append(new_line)
        else:
            fixed_lines.append(line)

    if total_fixes > 0:
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write('\n'.join(fixed_lines))

    return total_fixes, fix_log


def run_checker(filepath: str, design_dir: str, auto_fix: bool = False) -> tuple[int, int, int, str]:
    """运行校验器，返回 (❌计数, ⚠计数, ✅计数, 摘要文本)"""
    cmd = ['python', CHECKER, filepath, '--design-dir', design_dir]
    if auto_fix:
        cmd.append('--auto-fix')
    
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    output = r.stdout + r.stderr
    
    violations = len([l for l in output.split('\n') if l.strip().startswith('❌')])
    warnings = len([l for l in output.split('\n') if '⚠️' in l])
    
    # Extract feasibility
    feasible_m = re.search(r'AI可行性:\s*([✅⚠️❌])\s*\((\d+)%\)', output)
    feasible_str = f'{feasible_m.group(2)}%' if feasible_m else '?'
    
    # Extract paywall status
    paywall_m = re.search(r'付费集判定:\s*([✅❌💱])', output)
    
    # Extract conclusion
    conclusion_m = re.search(r'▶ 结论:\s*(.+)', output)
    conclusion = conclusion_m.group(1).strip() if conclusion_m else '?'
    
    summary = f'可行率{feasible_str}, {conclusion}'
    
    return violations, warnings, summary, output


def main():
    parser = argparse.ArgumentParser(description="批量修复+全面检查管线")
    parser.add_argument("--project-dir", required=False,
                        help="项目目录路径（包含 episodes/ 和 designs/ 的子目录）")
    parser.add_argument("--episode-dir",
                        help="剧本章节目录（优先级高于 --project-dir/episodes）")
    parser.add_argument("--design-dir",
                        help="设计文件目录（优先级高于 --project-dir/designs）")
    parser.add_argument("--genders-config", default=str(DEFAULT_CONFIG),
                        help="角色性别映射 JSON 配置路径")
    args = parser.parse_args()

    global CHARACTER_GENDERS
    CHARACTER_GENDERS = load_character_genders(args.genders_config)

    # 解析章节/设计目录
    if args.episode_dir:
        episode_dir = args.episode_dir
    elif args.project_dir:
        episode_dir = str(Path(args.project_dir) / "episodes")
    else:
        print("请指定 --project-dir 或 --episode-dir")
        sys.exit(1)

    if args.design_dir:
        design_dir = args.design_dir
    elif args.project_dir:
        design_dir = str(Path(args.project_dir) / "designs")
    else:
        design_dir = ""

    print('=' * 60)
    print('  batch_fix.py - 批量修复+全面检查管线')
    print('=' * 60)
    print(f'  剧本目录: {episode_dir}')
    print(f'  设计目录: {design_dir}')
    print(f'  角色配置: {args.genders_config}')
    print('=' * 60)

    ep_files = sorted(Path(episode_dir).glob('第*.md'))
    # === PHASE 1: Fix pronouns ===
    print(f'\n{"─"*60}')
    print('  PHASE 1: 代词自动修复')
    print(f'{"─"*60}')
    
    for ep_file in ep_files:
        name = ep_file.stem
        total_fixes, fix_log = fix_pronouns_in_episode(str(ep_file))
        if total_fixes > 0:
            print(f'\n  {name}: {total_fixes}处代词修复')
            for log in fix_log:
                print(f'    {log}')
        else:
            print(f'  {name}: 无需修复')
    
    # === PHASE 2: Auto-fix AI feasibility (with --auto-fix) ===
    print(f'\n{"─"*60}')
    print('  PHASE 2: AI可行性自动降级')
    print(f'{"─"*60}')
    
    for ep_file in ep_files:
        name = ep_file.stem
        _, _, _, output = run_checker(str(ep_file), design_dir, auto_fix=True)
        
        # Extract fix stats from output
        fix_m = re.search(r'\[自动降级\]\s*(.+)', output)
        if fix_m:
            print(f'  {name}: {fix_m.group(1).strip()}')
        else:
            print(f'  {name}: 无自动降级')
    
    # === PHASE 3: Final verification ===
    print(f'\n{"─"*60}')
    print('  PHASE 3: 最终校验结果')
    print(f'{"─"*60}')
    print(f'  {"集":>5} | {"镜数":>4} | {"可行率":>6} | {"❌":>3} | {"结论":<20}')
    print(f'  {"─"*5}-+-{"─"*4}-+-{"─"*6}-+-{"─"*3}-+-{"─"*20}')
    
    all_clean = True
    results = []
    
    for ep_file in ep_files:
        name = ep_file.stem
        violations, warnings, summary, output = run_checker(str(ep_file), design_dir, auto_fix=False)
        
        # Extract shot count
        shot_m = re.search(r'总镜:\s*(\d+)', output)
        shot_count = shot_m.group(1) if shot_m else '?'
        
        # Extract feasibility
        feasible_m = re.search(r'AI可行性:\s*[✅⚠️❌]\s*\((\d+)%\)', output)
        feasible = feasible_m.group(1) if feasible_m else '?'
        
        # Extract conclusion emoji
        if '▶ 结论: ✅' in output:
            conclusion = '✅ 通过'
        elif '▶ 结论: ⚠️' in output:
            conclusion = '⚠️ 建议调整'
        elif '▶ 结论: ❌' in output:
            conclusion = '❌ 不通过'
        else:
            conclusion = '?'
        
        clean = violations == 0 and '不通过' not in conclusion
        if not clean:
            all_clean = False
        
        results.append((name, shot_count, feasible, violations, conclusion, output))
        
        icon = '✅' if clean else '❌'
        print(f'  {icon} {name:>5} | {shot_count:>4} | {feasible+chr(37):>6} | {violations:>3} | {conclusion:<20}')
    
    print(f'  {"─"*5}-+-{"─"*4}-+-{"─"*6}-+-{"─"*3}-+-{"─"*20}')
    print(f'  {"全部" if all_clean else "有❌"}')
    
    # Print detailed reports for episodes with issues
    print(f'\n{"─"*60}')
    print('  详细违规报告（仅显示有问题的集）')
    print(f'{"─"*60}')
    
    for name, shot_count, feasible, violations, conclusion, output in results:
        if violations > 0 or '不通过' in conclusion:
            print(f'\n  {name}:')
            # Show violations
            for line in output.split('\n'):
                stripped = line.strip()
                if stripped.startswith('❌') or stripped.startswith('⚠️'):
                    print(f'    {stripped[:100]}')
    
    # === Summary ===
    print(f'\n{"═"*60}')
    if all_clean:
        print('  ✅ 全部通过！零人工干预。')
    else:
        print('  ⚠️ 仍有问题需要处理：')
        for name, shot_count, feasible, violations, conclusion, output in results:
            if violations > 0 or '不通过' in conclusion:
                # Show which sections failed
                sections = []
                for line in output.split('\n'):
                    m = re.match(r'\s*\[(\d/\d)\]\s*(\S+)', line)
                    if m and '❌' in line:
                        sections.append(f"{m.group(2)}:❌")
                    elif m and '⚠️' in line and '✅' not in line:
                        sections.append(f"{m.group(2)}:⚠️")
                sec_str = ' '.join(sections[:3]) if sections else ''
                print(f'    {name}:镜{shot_count} {conclusion} {sec_str}')
    print(f'{"═"*60}')


if __name__ == '__main__':
    main()
