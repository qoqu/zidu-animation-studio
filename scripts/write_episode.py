#!/usr/bin/env python3
"""
v0.2 SOP 质量门禁 — plan 详细段分镜校验器（v2.0 改造）
功能：
  --check-plan <plan>           校验 v0.2 plan 详细段是否带分镜（beat 标签 + 三幕）
  --check-plan --fix            缺分镜的集调 LLM 补分镜写回 plan
  --check-plan --dry-run        缺分镜的集生成补分镜 prompt（不调 LLM 不写回）

校验标准（v2.0 拍板）：
  - 每集 "## 第 N 集" 段必须含 ≥3 个 [beat:xxx] 标签
  - 必须含 3 段：建立 / 对抗 / 钩子结尾（任一缺一 FAIL）
  - 任一集 FAIL → exit 1
  - 全 PASS → exit 0
"""

import argparse
import os
import re
import sys
from pathlib import Path

# v1.1.10 GBK 保护（PowerShell 控制台）
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

# 触发 common.py 加载（路径修复）
sys.path.insert(0, str(Path(__file__).parent))
try:
    from common import setup_utf8_stdout  # noqa: F401
    setup_utf8_stdout()
except Exception:
    pass

# -----------------------------
# 校验逻辑
# -----------------------------

# 3 段分镜关键词
REQUIRED_SECTIONS = ['建立', '对抗', '钩子结尾']
# beat 标签下限
MIN_BEAT_TAGS = 3

# 详细段段头正则
EP_SECTION_RE = re.compile(r'^## 第 (\d+) 集', re.MULTILINE)
# 三幕小节起点
THREE_ACT_RE = re.compile(r'(?ms)^-\s*\*\*三幕\*\*\s*：\s*\n(.*?)(?=^\-\s*\*\*[^*]+\*\*\s*：|\n## |\Z)')
# beat 标签
BEAT_TAG_RE = re.compile(r'\[beat:(\w+)\]')


def parse_episode_sections(plan_text: str) -> list:
    """解析所有 "## 第 N 集" 段，返回 [{ep, body}] 列表"""
    matches = list(EP_SECTION_RE.finditer(plan_text))
    sections = []
    for i, m in enumerate(matches):
        ep = int(m.group(1))
        start = m.start()
        end = matches[i+1].start() if i+1 < len(matches) else len(plan_text)
        body = plan_text[start:end]
        sections.append({'ep': ep, 'body': body, 'start': start, 'end': end})
    return sections


def check_one_episode(ep: int, body: str) -> dict:
    """校验单集详细段"""
    beats = BEAT_TAG_RE.findall(body)
    # 三段分镜检查
    missing_sections = []
    for sec in REQUIRED_SECTIONS:
        # 找 "  - 建立（" / "  - 对抗（" / "  - 钩子结尾（" 等子项（注意是中文全角括号）
        if not re.search(rf'^\s*-\s*{re.escape(sec)}\s*[\(（]', body, re.MULTILINE):
            missing_sections.append(sec)
    beat_ok = len(beats) >= MIN_BEAT_TAGS
    sections_ok = len(missing_sections) == 0
    return {
        'ep': ep,
        'beat_tags': beats,
        'beat_count': len(beats),
        'missing_sections': missing_sections,
        'beat_ok': beat_ok,
        'sections_ok': sections_ok,
        'pass': beat_ok and sections_ok,
    }


def check_plan(plan_path: Path) -> tuple:
    """校验整个 plan，返回 (all_pass: bool, reports: list)"""
    if not plan_path.exists():
        print(f'[FAIL] 找不到 plan 文件: {plan_path}', file=sys.stderr)
        return False, []
    text = plan_path.read_text(encoding='utf-8')
    sections = parse_episode_sections(text)
    if not sections:
        print(f'[FAIL] plan 没有任何 "## 第 N 集" 段（v0.2 格式要求）', file=sys.stderr)
        return False, []
    reports = [check_one_episode(s['ep'], s['body']) for s in sections]
    all_pass = all(r['pass'] for r in reports)
    return all_pass, reports


def print_report(reports: list):
    """打印校验报告"""
    print('=' * 60)
    print('v0.2 plan 详细段分镜校验报告')
    print('=' * 60)
    for r in reports:
        status = 'PASS' if r['pass'] else 'FAIL'
        beats_str = ','.join(r['beat_tags']) if r['beat_tags'] else '(无)'
        print(f"\n[EP{r['ep']:02d}] {status}")
        print(f"  beat 标签: {r['beat_count']} 个 {beats_str}")
        if r['missing_sections']:
            print(f"  缺失分镜段: {','.join(r['missing_sections'])}")
    print()
    pass_n = sum(1 for r in reports if r['pass'])
    fail_n = sum(1 for r in reports if not r['pass'])
    print(f'汇总: {pass_n} PASS / {fail_n} FAIL / 共 {len(reports)} 集')
    print('=' * 60)


# -----------------------------
# 补分镜逻辑（--fix 时调 LLM）
# -----------------------------

# 补分镜 prompt 模板
FIX_PROMPT_TEMPLATE = """# 角色
你是漫剧剧本分镜师。基于分集元信息补完整 5 段分镜。

# 该集元信息
- 集数: 第{ep}集
- 时长: {duration}s ({tier})
- 核心冲突: {core_conflict}
- 爽点: {happy}
- 钩子: {hook}
- 出场角色: {characters}
- 场景: {scene}
- 关键道具: {props}

# 输出格式（严格按此 markdown 格式）
- 建立（0-{act1_end}s）：[beat:xxx] 0-5s 开场钩子:xxx。5-10s 抛冲突:xxx。10-30s 情绪点:xxx。
- 对抗（30-{act2_end}s）：[beat:xxx] 30-60s 冲突升级:xxx。60-80s 局部反转:xxx。
- 钩子结尾（{act2_end}-{duration}s）：[beat:xxx] xxx

# 硬约束
- 必须含 ≥3 个 [beat:xxx] 标签（4类选1：opening_wonder/opening_conflict/opening_reveal；underestimated；reversal/reveal；hook_suspense/hook_crisis/hook_mystery/hook_twist）
- 0-5s 必须是开场钩子（前三组之一）
- 总镜数: 120s 集 ≤30 镜，90s 集 ≤25 镜
- 单镜角色 ≤2，单镜道具 ≤3
- 钩子结尾必须含 1 个 hook_xxx 标签
- 文字简洁（每段 30-60 字），不要写完整对白（那是写剧本阶段的事）

# 输出（只输出三幕 markdown 块，不要解释）
"""


def build_fix_prompt(ep: int, body: str) -> str:
    """从 v0.2 详细段提取元信息构造补分镜 prompt"""
    def field(name):
        m = re.search(rf'-\s*\*\*{re.escape(name)}\*\*\s*：\s*(.+)', body)
        return m.group(1).strip() if m else '（未指定）'

    duration_str = field('时长档')
    # 解析 120s/90s
    m = re.search(r'(\d+)s', duration_str)
    duration = int(m.group(1)) if m else 90
    tier = 'opening' if 'opening' in duration_str else 'paywall' if 'paywall' in duration_str else 'normal'

    # 120s 集：建立 0-30s / 对抗 30-80s / 钩子 80-120s
    # 90s 集：建立 0-30s / 对抗 30-80s / 钩子 80-90s
    act1_end = 30
    act2_end = 80 if duration >= 100 else 80

    return FIX_PROMPT_TEMPLATE.format(
        ep=ep,
        duration=duration,
        tier=tier,
        core_conflict=field('核心冲突'),
        happy=field('爽点'),
        hook=field('钩子'),
        characters=field('出场角色'),
        scene=field('场景'),
        props=field('关键道具'),
        act1_end=act1_end,
        act2_end=act2_end,
    )


def call_llm_fix(prompt: str, model: str = 'qwen3.7-plus') -> str:
    """调 LLM 补分镜，返回 markdown 文本（用 OpenAI 兼容 API 调 DashScope）"""
    api_key = os.environ.get('DASHSCOPE_API_KEY', '')
    if not api_key:
        # 尝试从 .env 读
        env_path = Path(__file__).parent.parent / '.env'
        if env_path.exists():
            for line in env_path.read_text(encoding='utf-8').splitlines():
                if line.startswith('DASHSCOPE_API_KEY='):
                    api_key = line.split('=', 1)[1].strip()
                    break
    if not api_key:
        print('[FAIL] 未找到 DASHSCOPE_API_KEY，无法调 LLM', file=sys.stderr)
        return ''

    try:
        from openai import OpenAI
        client = OpenAI(
            api_key=api_key,
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[{'role': 'user', 'content': prompt}],
            temperature=0.3,
        )
        if resp.choices:
            return resp.choices[0].message.content.strip()
        return ''
    except ImportError:
        print('[FAIL] openai SDK 未安装，pip install openai', file=sys.stderr)
        return ''
    except Exception as e:
        print(f'[FAIL] LLM 调用失败: {e}', file=sys.stderr)
        return ''


def replace_three_act(body: str, new_three_act: str) -> str:
    """替换"三幕"小节内容"""
    # 清理 LLM 可能返回的 markdown 包裹
    cleaned = re.sub(r'^```(?:markdown)?\s*\n', '', new_three_act.strip())
    cleaned = re.sub(r'\n```\s*$', '', cleaned)
    # 确保每段以 "  - " 开头（保持与原 markdown 缩进一致）
    lines = []
    for line in cleaned.split('\n'):
        line = line.strip()
        if not line:
            continue
        if not line.startswith('-'):
            line = '- ' + line
        # 转为两级缩进
        if not line.startswith('  - '):
            line = '  ' + line
        lines.append(line)
    if not lines:
        return body
    new_block = '- **三幕**：\n' + '\n'.join(lines) + '\n'
    if THREE_ACT_RE.search(body):
        return THREE_ACT_RE.sub(new_block, body, count=1)
    else:
        # 没找到三幕小节，在 关键道具 后插入
        insert_after = re.search(r'-\s*\*\*关键道具\*\*\s*：.*\n', body)
        if insert_after:
            return body[:insert_after.end()] + new_block + body[insert_after.end():]
        return body + '\n' + new_block


# -----------------------------
# CLI
# -----------------------------

def main():
    parser = argparse.ArgumentParser(description='v0.2 plan 详细段分镜校验器')
    parser.add_argument('--check-plan', dest='plan', metavar='FILE', help='校验 v0.2 plan 详细段')
    parser.add_argument('--fix', action='store_true', help='缺分镜时调 LLM 补分镜写回 plan')
    parser.add_argument('--dry-run', action='store_true', help='只列缺分镜集+补分镜 prompt，不调 LLM 不写回')
    parser.add_argument('--model', default='qwen3.7-plus', help='LLM 模型（默认 qwen3.7-plus）')
    args = parser.parse_args()

    if not args.plan:
        parser.print_help()
        print('\n[用法示例]')
        print('  python scripts/write_episode.py --check-plan source/episode_plan.md')
        print('  python scripts/write_episode.py --check-plan source/episode_plan.md --dry-run')
        print('  python scripts/write_episode.py --check-plan source/episode_plan.md --fix')
        return 1

    plan_path = Path(args.plan).resolve()
    all_pass, reports = check_plan(plan_path)
    print_report(reports)

    if all_pass:
        print('\n[OK] 所有集分镜齐全，无需补')
        return 0

    # 有 FAIL
    fail_eps = [r for r in reports if not r['pass']]
    print(f'\n[FAIL] {len(fail_eps)} 集分镜不完整')

    if not args.fix and not args.dry_run:
        print('[提示] 加 --dry-run 看补分镜 prompt，或加 --fix 调 LLM 自动补')
        return 1

    # 干跑 / 实跑
    text = plan_path.read_text(encoding='utf-8')
    for r in fail_eps:
        print(f'\n--- EP{r["ep"]:02d} 补分镜 prompt ---')
        # 找原 section
        ep_sections = parse_episode_sections(text)
        ep_body = next((s['body'] for s in ep_sections if s['ep'] == r['ep']), '')
        if not ep_body:
            print(f'  [WARN] 找不到 EP{r["ep"]} 段')
            continue
        prompt = build_fix_prompt(r['ep'], ep_body)
        if args.dry_run:
            print(prompt)
            continue
        # 实跑：调 LLM
        print(f'  调 LLM ({args.model}) 补分镜...')
        new_three_act = call_llm_fix(prompt, args.model)
        if not new_three_act:
            print(f'  [FAIL] EP{r["ep"]} 补分镜失败，跳过')
            continue
        # 替换
        new_body = replace_three_act(ep_body, new_three_act)
        # 写回原 plan
        # 找到 ep_body 在 text 中的位置，替换
        idx = text.find(ep_body)
        if idx == -1:
            print(f'  [FAIL] EP{r["ep"]} 段定位失败，跳过')
            continue
        text = text[:idx] + new_body + text[idx+len(ep_body):]
        print(f'  [OK] EP{r["ep"]} 补分镜完成')

    if args.fix:
        plan_path.write_text(text, encoding='utf-8')
        print(f'\n[OK] plan 已写回: {plan_path}')
        # 重新校验
        print('\n--- 重新校验 ---')
        all_pass2, reports2 = check_plan(plan_path)
        print_report(reports2)
        return 0 if all_pass2 else 1

    return 1


if __name__ == '__main__':
    sys.exit(main())
