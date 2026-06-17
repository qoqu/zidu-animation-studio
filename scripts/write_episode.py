#!/usr/bin/env python3
"""
单集写作脚本 - 生成逻辑版
功能：选择呈现方式，不是写剧本
核心逻辑：这个场景，观众会这样看...
"""

import re
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
import argparse
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

def load_plan(plan_file: str) -> dict:
    """加载分集规划"""
    with open(plan_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 提取总集数
    episodes_match = re.search(r'- 总集数: (\d+)集', content)
    total_episodes = int(episodes_match.group(1)) if episodes_match else 80
    
    # 提取赛道
    genre_match = re.search(r'- 目标赛道: (.+)', content)
    genre = genre_match.group(1).strip() if genre_match else "待确定"
    
    return {
        "total_episodes": total_episodes,
        "genre": genre
    }

def load_characters(char_file: str) -> list:
    """加载角色档案"""
    with open(char_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    characters = []
    char_matches = re.findall(r'## (.+)', content)
    for name in char_matches:
        characters.append(name.strip())
    
    return characters

def generate_episode_template(episode_num: int, plan: dict, characters: list) -> str:
    """
    生成单集剧本模板
    注意：这不是填空模板。你手上应该有已经提取好的「冲突点+爽点+钩子」，
    用这些素材重新拼一个故事，不是打开小说一句句翻。
    """
    
    # 确定幕
    if episode_num <= 10:
        act = "第一幕：建立"
    elif episode_num <= 40:
        act = "第二幕：对抗"
    else:
        act = "第三幕：高潮"
    
    # 确定是否有特殊要求
    is_first = episode_num == 1
    is_hook = episode_num % 2 == 0  # 每2集一个钩子
    is_climax = episode_num % 10 == 0  # 每10集一个大爽点
    is_pay = episode_num == 10 or (episode_num > 10 and (episode_num - 10) % 20 == 0)
    
    # 选择角色（每集最多2个主要角色+1个场景）
    main_chars = characters[:2] if len(characters) >= 2 else characters
    
    template = f"""# 第{episode_num:02d}集

## 写这集之前，先回答三个问题

**问题1：这集在推进哪个核心冲突？**
（写一句话的冲突目标。如果写不出来，这集不该存在。）
→ 

**问题2：从提取的素材中，这集要服务的爽点/钩子是什么？**
（从 analysis_report.md 的 
"""
    
    return template

def generate_first_episode_guide() -> str:
    """生成首集特别指南"""
    return """
# 首集写作特别指南

## 黄金90秒公式

### 前3-5秒：破屏
- 方式1：强反差/强悬念（40%免费集用此）
  - 公式：反常识设定 + 视觉冲击画面 + 短句台词
  - 例：我能看见所有人的血条，在我们家保姆的血条后面，我看到了'LV.999(形态:黄昏古神)'的字样。

- 方式2：信息降落伞（60%免费集用此）
  - 公式：前情浓缩(1句) + 本集目标(1句) + 冲突点(1个)
  - 例：我穿越水浒成了武大郎，开局便迎娶了潘金莲，想到她不光要给自己戴绿帽，还要给自己喂毒药，于是我准备跑路。

- 方式3：炸裂引子+世界观介绍（异世界观必用）
  - 公式：引子(爽点+人设) + 世界观旁白/字幕 + 视觉化场景

### 1分钟内：交代背景
- 快速建立人设（标志性动作/金句/道具）
- 抛出核心冲突
- 建立世界观（如需要）

### 结尾：必留钩子
- 危机降临/金手指能力施展/即将反转等
- 必须有动作/反转，不能只是"然后..."

## 首集人设标签可视化（3集内完成）

### 主角
- [ ] 1个标志性动作
- [ ] 1句高频金句
- [ ] 1个专属道具
- [ ] 1个小缺陷（增加活人感）

### 配角
- [ ] "看似【外在标签】其实【内在性格】"
- [ ] 与主角的化学反应

## 首集常见错误
- ❌ 开场太常规（撞车重生老套）
- ❌ 金手指能力没限制
- ❌ 反击过程太顺利
- ❌ 铺垫过长、对话拖沓
- ❌ 一来一回吵架（嘴炮）

## 首集正确示例

### 开场（前5秒）
[1]内.高中教室走廊-放学

▲特写:林小雨的帆布鞋，鞋带松了也没发现
▲画外音(闺蜜陈悦，娇嗲)
小雨，你男朋友说今晚约会...
▲林小雨转身，阳光刺眼，看见陈悦正用她的手机自拍。
▲特写：手机屏幕上，是她和"男友"的亲密合照

陈悦（凑近，香水味刺鼻)
可怜的小雨，别怪我抢你男朋友
要怪就怪你自己...

▲镜头下移：陈悦脚尖故意碾过林小雨的鞋带
▲林小雨踉跄，书包带断裂，课本散落一地
▲陈悦高跟鞋踩住物理课本，俯身耳语
你配吗?一个连校服都洗不干净的土包子。

### 结尾（钩子）
▲林小雨狂奔，没注意红灯
▲刺耳刹车声——
▲慢镜头:她飞出去的马尾辫，散落的橡皮擦，飘在空中的校牌
▲黑屏
陌生男声(低沉)
想知道真相吗?
林小雨猛然睁眼
→悬念:这不是医院，她回到了昨天早自习!
"""

def main():
    parser = argparse.ArgumentParser(description="生成单集剧本模板")
    parser.add_argument("--plan", help="分集规划路径")
    parser.add_argument("--characters", help="角色档案路径")
    parser.add_argument("--episode", type=int, help="集数")
    parser.add_argument("--output-dir", default="source/episodes", help="输出目录")
    parser.add_argument("--check", metavar="FILE", help="检查代词+结构合规，不生成模板")
    args = parser.parse_args()
    
    # --check 模式（只检查不生成）—— 已迁移至 check_episode.py
    if args.check:
        import subprocess
        checker = Path(__file__).parent / "check_episode.py"
        cmd = [sys.executable, str(checker), args.check]
        print("[write_episode.py --check] 已迁移 → check_episode.py（统一校验器）")
        sys.exit(subprocess.call(cmd))

    # 无--check且无--plan→提示
    if not args.plan or not args.characters or not args.episode:
        parser.print_help()
        return

    # 加载数据
    plan = load_plan(args.plan)
    characters = load_characters(args.characters)

    # 生成模板
    template = generate_episode_template(args.episode, plan, characters)

    # 首集附加指南
    if args.episode == 1:
        template += generate_first_episode_guide()

    # 保存
    output_path = Path(args.output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    episode_file = output_path / f"第{args.episode:02d}集.md"
    with open(episode_file, 'w', encoding='utf-8') as f:
        f.write(template)

    print(f"[OK] 第{args.episode}集模板已保存: {episode_file}")
    print(f"\n[清单] 本集要求:")
    act = '第一幕：建立' if args.episode <= 10 else '第二幕：对抗' if args.episode <= 40 else '第三幕：高潮'
    print(f"- 所属幕: {act}")
    specials = []
    if args.episode == 1: specials.append('首集')
    if args.episode % 2 == 0: specials.append('钩子集')
    if args.episode % 10 == 0: specials.append('大爽点')
    if args.episode == 10 or (args.episode > 10 and (args.episode - 10) % 20 == 0): specials.append('付费卡点')
    print(f"- 特殊标记: {' '.join(specials)}")
    print(f"- 建议镜头数: 20-30")
    print(f"- 目标字数: 500-700字")
    print(f"\n[提示] 写完剧本后执行 `--check {episode_file}` 验证代词合规")

if __name__ == "__main__":
    main()
