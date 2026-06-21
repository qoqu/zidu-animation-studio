"""v4.0.16 题材自动分类器骨架（不调 LLM，纯关键词统计）。

修真支持层：从 source_novel.md 头 3000 字扫 5 题材特征词，
按命中数排序，命中数最高者选为 genre_code。
可选 --write 写入 project_spec.json.genre_code。
"""
import re
import json
import sys
import argparse
from pathlib import Path

# 修真支持：PowerShell GBK 控制台保护
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 5 题材特征词（与 genre_lexicon.json 修真 positive 词表不冲突，分类器自己维护）
# 修真特征词（修真景物+修真动作+修真人物+修真器物）
XX_FEATURES = [
    "玄冰宫", "器道宗", "洞府", "石屋", "祠堂", "论道台", "山门", "宗门", "道场", "祭坛",
    "法宝", "飞剑", "法器", "玉简", "玉碟", "留音石", "丹炉", "丹药", "灵丹", "符箓", "符篆",
    "符文", "阵法", "阵眼", "法阵", "本命", "法力", "真气", "灵力", "灵气", "元气", "气血",
    "器道", "器灵", "剑灵", "剑胚", "飞剑", "飞升", "渡劫", "元婴", "元神", "魂魄", "识海", "丹田",
    "修士", "灵根", "道心", "心法", "功法", "道法", "神通", "法术", "法诀", "术法",
    "宗门", "山门", "道场", "祭坛", "师门", "掌门", "长老", "弟子", "闭关", "修炼", "境界",
    "练气", "筑基", "金丹", "元婴", "出窍", "渡劫", "飞升",
    "法力高强", "神通广大", "剑光逼人", "法力无边", "灵气逼人",
    "萧玗", "柳如烟", "沈墨寒", "伊莎贝拉", "器道宗", "玄冰宫", "山巅", "山崖",
]

# 现代都市特征词
URBAN_FEATURES = [
    "电梯", "电梯门", "写字楼", "百叶窗", "玻璃杯", "办公桌", "电脑", "手机", "公交", "地铁",
    "出租车", "商场", "超市", "酒吧", "街道", "马路", "公寓", "楼梯", "扶手", "台灯", "吊灯",
    "咖啡", "咖啡馆", "咖啡厅", "公司", "办公室", "总监", "经理", "老板", "员工", "职场", "上班",
    "通勤", "加班", "KPI", "OKR", "述职", "晋升", "工资", "薪资", "年终奖",
    "男朋友", "女朋友", "老公", "老婆", "相亲", "恋爱", "约会", "结婚", "离婚", "房子", "房贷",
    "汽车", "开车", "驾照", "高速", "导航", "外卖", "快递", "网购", "双十一",
]

# 民国谍战特征词
REPUBLIC_FEATURES = [
    "民国", "军统", "中统", "旗袍", "长衫", "烟馆", "黄包车", "青帮", "军火", "军装",
    "情报", "电报", "密电", "密码本", "联络点", "潜伏", "军统局", "总裁",
    "先生", "太太", "小姐", "少奶奶", "老爷", "少爷", "丫鬟", "管家", "姨太太", "舞女",
    "老上海", "十里洋场", "百乐门", "舞厅", "爵士乐", "留声机", "香烟", "雪茄",
    "同志", "战友", "地下党", "卧底", "叛徒", "接头", "暗号", "情报员", "特工",
    "枪", "手枪", "步枪", "盒子炮", "驳壳枪", "勃朗宁", "军刀", "匕首",
    "上海滩", "南京路", "外滩", "霞飞路", "法租界", "公共租界", "巡捕房", "警察局", "宪兵队",
]

# 未来科幻特征词
SCIFI_FEATURES = [
    "星际", "光速", "曲率", "跃迁", "量子", "人工智能", "AI", "机器人", "仿生人",
    "赛博", "赛博朋克", "外太空", "空间站", "月球基地", "火星", "克隆", "全息", "纳米",
    "虚拟现实", "VR", "AR", "脑机接口", "意识上传", "数字生命", "基因编辑", "基因改造",
    "飞船", "战舰", "星际飞船", "太空船", "激光", "电磁炮", "等离子", "反物质",
    "外星人", "异形", "异星", "平行宇宙", "时间旅行", "时空穿梭",
    "机械义肢", "义体", "机械臂", "机械腿", "植入芯片", "神经接口", "脑控",
    "全息投影", "全息屏幕", "虚拟形象", "AI 助手", "智能管家",
]

# 校园青春特征词
CAMPUS_FEATURES = [
    "教室", "课桌", "黑板", "讲台", "操场", "篮球", "校服", "课本", "书包",
    "高考", "大学", "中学", "小学", "老师", "学生", "校园", "同学", "中考", "期末",
    "食堂", "图书馆", "宿舍", "寝室", "室友", "班主任", "辅导员", "校长", "教导主任",
    "开学", "毕业", "暑假", "寒假", "校运会", "运动会", "文艺汇演", "升旗仪式",
    "数学", "语文", "英语", "物理", "化学", "生物", "历史", "地理", "政治",
    "同桌", "暗恋", "表白", "分手", "初恋", "前男友", "前女友", "闺蜜", "兄弟",
    "大学录取通知书", "毕业典礼", "高考状元", "保送", "考研", "公务员",
]

GENRE_FEATURES = {
    "ancient_xianxia": XX_FEATURES,
    "modern_urban": URBAN_FEATURES,
    "republic_espionage": REPUBLIC_FEATURES,
    "future_scifi": SCIFI_FEATURES,
    "campus_youth": CAMPUS_FEATURES,
}

GENRE_LABELS = {
    "ancient_xianxia": "古风·修仙",
    "modern_urban": "现代·都市",
    "republic_espionage": "民国·谍战",
    "future_scifi": "未来·科幻",
    "campus_youth": "校园·青春",
}

DEFAULT_GENRE = "ancient_xianxia"
SAMPLE_CHARS = 3000  # 头 3000 字抽样


def classify_genre(novel_path: Path) -> tuple[str, dict[str, int]]:
    """从源小说头 3000 字分类题材。返回 (genre_code, hit_count_dict)。"""
    if not novel_path.exists():
        return DEFAULT_GENRE, {g: 0 for g in GENRE_FEATURES}

    text = novel_path.read_text(encoding="utf-8")[:SAMPLE_CHARS]
    hits = {}
    for genre, features in GENRE_FEATURES.items():
        n = sum(1 for f in features if f in text)
        hits[genre] = n

    if max(hits.values()) == 0:
        return DEFAULT_GENRE, hits

    best = max(hits.items(), key=lambda x: x[1])
    return best[0], hits


def write_genre_to_spec(project_root: Path, genre_code: str) -> None:
    """写入 project_spec.json.genre_code 字段（保留其他字段）。"""
    spec_path = project_root / "ctl" / "project_spec.json"
    if not spec_path.exists():
        print(f"⚠️ 找不到 {spec_path}")
        return
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    old = spec.get("genre_code", "<未设置>")
    spec["genre_code"] = genre_code
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ genre_code: {old} → {genre_code} ({GENRE_LABELS.get(genre_code, '?')})")


def main():
    parser = argparse.ArgumentParser(description="v4.0.16 题材自动分类器（关键词统计版）")
    parser.add_argument("--novel", type=str, required=True, help="源小说路径（md/txt）")
    parser.add_argument("--project-root", type=str, default=None, help="项目根目录（--write 时必填）")
    parser.add_argument("--write", action="store_true", help="写入 project_spec.json.genre_code")
    args = parser.parse_args()

    novel_path = Path(args.novel)
    genre, hits = classify_genre(novel_path)

    print(f"=== 题材分类结果 ===")
    print(f"源小说: {novel_path}")
    print(f"抽样: 头 {SAMPLE_CHARS} 字")
    print()
    print(f"命中数:")
    for g, n in sorted(hits.items(), key=lambda x: -x[1]):
        marker = " ← 选" if g == genre else ""
        print(f"  {GENRE_LABELS.get(g, g):12s}: {n}{marker}")
    print()
    print(f"✅ 分类结果: {genre} ({GENRE_LABELS.get(genre, '?')})")

    if args.write:
        if not args.project_root:
            print("❌ --write 必须配合 --project-root")
            sys.exit(1)
        project_root = Path(args.project_root)
        write_genre_to_spec(project_root, genre)


if __name__ == "__main__":
    main()
