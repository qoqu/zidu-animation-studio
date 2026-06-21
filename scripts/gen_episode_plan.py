"""Stage 0.2 全集骨架生成器

v4.0.8：基于 references/script-format-standard.md 全文规则 + novel _full_scan.md
高潮段定位 + source.md 剧情段落 + character_profiles.md 角色，调用 LLM 拆出全集
骨架。**不固定集数**——按核心剧情拆，看能拍多少集。

**关键变更**（v4.0.6 → v4.0.7）：
- 取消"单集 30s 漫剧"硬约束 → 改为 90s/120s 分档（首集/付费点集 120s，普通 90s）
- 取消"每集 6-8 镜头"硬约束 → 改为 20-30 镜（首集/付费集可放宽至 38 镜）
- 注入 script-format-standard.md 全文规则到 SYSTEM_PROMPT
- 4 类钩子"选 1"（不是 ≥3）
- 单镜物体数 ≤3、段内镜头密度 100字/5镜
- beat 标签四组硬门禁
- 不创造新剧情铁律

**关键变更**（v4.0.7 → v4.0.8）：
- 主表改为工具兼容格式（9列：集号/时长档/幕/核心冲突/爽点/钩/付费点/字数/镜数），下游 design_episode.py 无需 fallback 解析
- 详细段保留完整元信息（核心情绪/对应高潮段/出场角色/场景/关键道具/三幕）

输入：
  - <project>/source/_full_scan.md
  - <project>/source/analysis_report.md
  - <project>/source/source.md
  - <project>/source/character_profiles.md
  - <project>/source/_conflict_map.md
  - <project>/source/_pacing_plan.md

输出：
  - <project>/source/episode_plan.md（4-6 集全集骨架 + 情绪曲线 + 时长分档）

使用：
  python scripts/gen_episode_plan.py --project <项目目录>
"""
import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# 强制 stdout UTF-8（防 GBK 控制台）
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

DEFAULT_MODEL = 'qwen3.7-plus'

# 单集时长分档（来自 references/script-format-standard.md）
DURATION_TIERS = {
    'standard': {'seconds': 90, 'shot_range': '20-30', 'word_range': '500-700'},
    'opening': {'seconds': 120, 'shot_range': '20-38', 'word_range': '500-700'},
    'paywall': {'seconds': 120, 'shot_range': '20-38', 'word_range': '500-700'},
}

# 剧本规范文档路径（v4.0.7 新增：注入到 SYSTEM_PROMPT）
SCRIPT_FORMAT_PATH = Path(__file__).parent.parent / 'references' / 'script-format-standard.md'


def load_script_format_spec() -> str:
    """加载剧本规范文档全文（注入到 SYSTEM_PROMPT 当硬约束）"""
    if not SCRIPT_FORMAT_PATH.exists():
        return '⚠️ script-format-standard.md 不存在，LLM 拆集无规范可依'
    return SCRIPT_FORMAT_PATH.read_text(encoding='utf-8')


SYSTEM_PROMPT = """你是漫剧集数规划师。你的任务：把核心剧情拆成"全集骨架"。

**关键约束**：

## 1. 单集时长分档（必须按用途选）
- **普通集**：90秒，20-30 镜，500-700 字
- **开场集（EP01）/付费点集**：120秒，20-38 镜，500-700 字
- **不能用 30s 集**——30s 是 A.1 后期拼接视频长度，不是单集时长

## 2. 单集结构（90秒标准，首集/付费点集 120秒）
- **前段 0-30秒：触发**
  - 0-5秒：开场钩子（强反差/强悬念/信息降落伞，3选1）
  - 5-10秒：抛冲突（引发本集核心冲突）
  - 10-30秒：第一个爽点登场（冲突建立/身份展露）
- **中段 30-80秒：冲突推进（对话+动作/特效 ≥ 7:3）**
  - 30-60秒：冲突升级（主角应对冲突，遭遇困难）
  - 60-80秒：局部反转（情节出现转折）
- **后段 80-90秒：钩子结尾（4类钩子选1）**

## 3. 4类钩子（4选1）
1. 剧情反转
2. 新设定/能力揭露
3. 故事高光/打脸时刻
4. 核心"梗"/名场面

## 4. 段内镜头密度（铁律）
**100字剧情最多 5 镜**。日常戏 2-3 镜/100字，冲突激烈处 5 镜/100字。

## 5. 单镜物体数 ≤3（AI生成质量边界）
道具/物品总数 ≤3。多个同类物体算1个。

## 6. 每镜角色数 ≤2
群像反应镜可放宽至 ≤5 人（仅限全景/中景，不做面部特写，单集不超 2 个群像镜）

## 7. 每集台词 ≤5 句（高潮对战可弹性放宽至 8 句）
超 5 句部分每 2 句后必须插 1 个情绪空镜/静默反应画面。

## 8. 不创造新剧情铁律
- 核心剧情、角色行为、事件走向必须来自源小说素材
- 允许的演绎：把原著一句话展开成镜头画面，把心理活动改为表情特写
- 禁止的行为：添加原著不存在的新角色、新事件、新冲突、新伏笔
- 不做"黑影抓手救人"等加戏行为

## 9. 改编不是翻译，是重构
- 不照搬小说段落顺序
- 不保留大段心理描写
- 不保留无冲突独角戏
- 不保留背景解释
- 从冲突最直接的画面开始，不铺垫
- 只保留核心冲突和爽点，其余砍掉
- 每集只服务一个冲突/爽点，不要贪多

## 10. 时间线自洽
- 每镜引入的道具/物品/人物状态必须处于角色在该时间点应拥有的范围内
- 写每场戏前问：这个角色在这个时间点，拥有这个物品/关系的逻辑前提是什么

## 11. 导语式人物
- 角色出场的第一个镜头必须完成三定：定身份、定状态、定关系
- 前 3 个镜头没让观众看明白角色 = 废镜

## 12. 镜头动作难度分级（v4.0 AI能力边界）
- ✅ 友好：站立/走路/对话/表情/眼神特写/环境空镜
- ⚠️ 需拆解：打斗/同时两件事/手部精细/换装（写"动作A→动作B"）
- ❌ 不可行：物理细节交互（烟头烧穿衣物/液体溅皮肤/刀刃切布料）/3人以上同步复杂动作/变形

## 13. 拍板点（来自 R3/R4 拍板，不可违反）
- **30s 只埋钩子不打脸**：开篇只能埋悬念、不能立即打脸
- **前 5 秒爆点**：开篇 0-5s 必须是直接冲突/转折/视觉奇观
- **打脸循环**：被低估→展示实力→打脸（至少1次完整循环）
- **反转/揭露**：至少 1 个 reversal 或 reveal 标签

## 14. 输出格式（Markdown）—— v0.2 工具兼容版
```
# 全集骨架（v0.X）

## 集数总览
| 集号 | 时长档 | 幕 | 核心冲突 | 爽点 | 钩 | 付费点 | 字数 | 镜数 |
|------|--------|----|----------|------|----|--------|------|------|
| 1    | opening | 建立 | 萧珩发现两年心血被毁，撞破道侣与大师兄私情，愤而脱离玄冰宫。 | 撕婚书脱身 | ✅ |  | 650 | 30 |
| 2    | normal  | 对抗 | 萧珩凭残片求入器道宗，遭守门弟子轻视，最终被长老识破残片价值。 | 残片被识破 | ✅ |  | 550 | 25 |
| 5    | paywall | 高潮 | 萧珩当众揭穿沈墨寒抄袭与私通，休妻打脸，心境圆满。 | 证据确凿反派身败名裂 | ✅ | ✅ | 680 | 35 |

**表中标记规则**：
- "爽点/钩/付费点"列：有则用 ✅ 标记（高光/打脸/重大事件），无则填空
- 文本描述不必在表里写完整（详细描述在下面"第 X 集"详细段）

## 情绪曲线
```
情绪
10│                     ╱╲ (10)
 8│                    ╱  ╲
 6│              ╱╲   ╱    ╲
 5│        ╱╲   ╱  ╲ ╱      ╲
 4│   ╱╲  ╱  ╲ ╱    ╲        ╲
 3│  ╱  ╲╱    ╲      ╲        ╲
 0└─────────────────────────────→ 集
   1    2    3    4    5
```

## 第 1 集：[标题]
- **时长档**：opening (120s)
- **核心冲突**：xxx（详细描述）
- **核心情绪**：压抑→决绝
- **对应高潮段**：第5章、第4章
- **出场角色**：萧珩、沈墨寒、柳如烟
- **场景**：玄冰宫萧珩洞府（暗冷冰雪色调）
- **关键道具**：碎玉简、婚书
- **三幕**：
  - 建立（0-30s）：xxx 镜头
  - 对抗（30-80s）：xxx
  - 钩子结尾（80-90s）：xxx（4类钩子选1）
- **爽点**：xxx
- **钩子**：xxx（必须从 4 类钩子选 1）

## 第 2 集：...
```

**绝对不允许**：
- 凭空加原作没有的剧情
- 把多个高潮段塞进一集
- 跳过某高潮段
- 把低密度章节（无冲突）单独成集
- 单集超过 38 镜头
- 写 30s 单集（90s/120s 是硬档）
- 钩子超过 1 类（4类钩子选1）
- 单镜超过 2 角色
- 单镜超过 3 道具
"""


def build_user_prompt(project_dir: Path) -> str:
    """构造 LLM prompt：把小说高潮段 + 剧情段落 + 角色档案塞进去，让 LLM 拆集"""
    parts = []

    # 1. 剧情段落
    src_path = project_dir / 'source' / 'source.md'
    if not src_path.exists():
        return f'❌ source/source.md 不存在: {src_path}'
    src = src_path.read_text(encoding='utf-8')
    parts.append('## 剧情段落（核心剧情，全集骨架的素材）\n')
    m = re.search(r'## 剧情段落\n([\s\S]*?)(?=\n## |\Z)', src)
    if m:
        parts.append(m.group(1).strip())
        parts.append('')

    # 2. 高潮段定位
    fs_path = project_dir / 'source' / '_full_scan.md'
    if fs_path.exists():
        fs = fs_path.read_text(encoding='utf-8')
        parts.append('## 高潮段定位（候选，来源：小说章节扫描）\n')
        climax_blocks = re.findall(r'### 高潮段 \d+:[^\n]*\n[\s\S]*?(?=\n### |\n## |\Z)', fs)
        for b in climax_blocks:
            parts.append(b.strip())
            parts.append('')
    else:
        parts.append('## 高潮段定位\n未提供 _full_scan.md\n')

    # 3. 主要角色
    parts.append('## 主要角色（来源：character_profiles.md）\n')
    cp_path = project_dir / 'source' / 'character_profiles.md'
    if cp_path.exists():
        cp = cp_path.read_text(encoding='utf-8')
        char_names = re.findall(r'^## (.+)$', cp, re.M)
        parts.append('、'.join(char_names))
    else:
        m = re.search(r'## 主要角色\n([\s\S]*?)(?=\n## |\Z)', src)
        if m:
            names = re.findall(r'^- (\S+)', m.group(1), re.M)
            parts.append('、'.join(names))
    parts.append('')

    # 4. 核心冲突
    parts.append('## 核心冲突（来源：analysis_report.md）\n')
    ar_path = project_dir / 'source' / 'analysis_report.md'
    if ar_path.exists():
        ar = ar_path.read_text(encoding='utf-8')
        m = re.search(r'## 核心冲突[^\n]*\n([\s\S]*?)(?=\n## |\Z)', ar)
        if m:
            parts.append(m.group(1).strip())
    parts.append('')

    # 5. 视觉风格
    m = re.search(r'## 视觉风格\n(.+)', src)
    if m:
        parts.append('## 视觉风格\n' + m.group(1).strip())

    return '\n'.join(parts)


def call_llm(user_prompt: str, system: str, model: str) -> str:
    """调用 dashscope 兼容 chat 接口"""
    from openai import OpenAI
    client = OpenAI(
        api_key=os.environ.get('DASHSCOPE_API_KEY', ''),
        base_url='https://dashscope.aliyuncs.com/compatible-mode/v1',
    )
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {'role': 'system', 'content': system},
            {'role': 'user', 'content': user_prompt},
        ],
        temperature=0.7,
        max_tokens=6000,
    )
    return resp.choices[0].message.content.strip()


def main():
    ap = argparse.ArgumentParser(description='Stage 0.2 全集骨架生成器')
    ap.add_argument('--project', default='.', help='项目目录')
    ap.add_argument('--model', default=DEFAULT_MODEL, help='LLM 模型名')
    args = ap.parse_args()

    project_dir = Path(args.project)
    if not project_dir.exists():
        print(f'❌ 项目目录不存在: {project_dir}', file=sys.stderr)
        sys.exit(1)

    source_dir = project_dir / 'source'
    if not source_dir.exists():
        print(f'❌ source/ 目录不存在: {source_dir}', file=sys.stderr)
        sys.exit(1)

    print(f'[0.2] 开始生成全集骨架...')
    print(f'  项目: {project_dir}')

    # 1. 注入剧本规范到 SYSTEM_PROMPT
    spec = load_script_format_spec()
    system_with_spec = SYSTEM_PROMPT + '\n\n---\n\n## 剧本规范全文（v4.0.7 注入硬约束）\n\n' + spec

    # 2. 构造 user prompt
    user_prompt = build_user_prompt(project_dir)
    print(f'  prompt 长度: {len(user_prompt)} 字符')
    print(f'  system prompt 长度: {len(system_with_spec)} 字符（含规范全文）')

    # 3. 调 LLM
    model = args.model
    print(f'  调用 LLM: {model}')
    try:
        content = call_llm(user_prompt, system_with_spec, model)
    except Exception as e:
        print(f'❌ LLM 调用失败: {e}', file=sys.stderr)
        sys.exit(1)

    # 4. 写入 episode_plan.md
    plan_path = source_dir / 'episode_plan.md'
    header = f'<!-- 自动生成于 {datetime.now().strftime("%Y-%m-%d %H:%M:%S")} | 工具: scripts/gen_episode_plan.py v4.0.8 | model: {model} | 含 script-format-standard.md 全文规范注入 -->\n\n'
    plan_path.write_text(header + content, encoding='utf-8')
    print(f'  ✓ episode_plan.md 已保存: {plan_path}')
    print(f'    长度: {len(content)} 字符')

    # 5. 统计
    episode_count = len(re.findall(r'^## 第 \d+ 集', content, re.M))
    print(f'  拆出集数: {episode_count} 集')

    # 6. 时长档统计
    opening_count = len(re.findall(r'(?:opening|开场集)', content, re.I))
    paywall_count = len(re.findall(r'(?:paywall|付费)', content, re.I))
    print(f'  时长档：开场集 {opening_count} / 付费点集 {paywall_count} / 普通集 {episode_count - opening_count - paywall_count}')

    print(f'\n[0.2] 全集骨架生成完毕。')
    print(f'  下一步: 人工 review episode_plan.md → 拍板每集落点 → 进入 0.3a 单集剧本')


if __name__ == '__main__':
    main()
