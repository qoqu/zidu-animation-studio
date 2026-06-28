"""v4.0.14 题材自适应过滤词表加载器。

设计：词库存为独立 JSON 文件（rules/genre_lexicon.json），支持手动编辑更新。
本模块负责加载 + 编译成 regex 模式，供 build_novel_env_shot_index 调用。
"""
import re
import json
from pathlib import Path

DEFAULT_LEXICON_PATH = Path(__file__).parent.parent / "rules" / "genre_lexicon.json"

# 项目默认题材（未在 project_spec.json 写明时使用）
DEFAULT_GENRE = "ancient_xianxia"

# 缓存避免重复加载
_cache: dict = {}


def load_genre_lexicon(lexicon_path: Path = DEFAULT_LEXICON_PATH) -> dict:
    """加载词库文件。"""
    if "lexicon" not in _cache or _cache.get("path") != str(lexicon_path):
        if not lexicon_path.exists():
            return {"version": "0", "genres": {}}
        try:
            _cache["lexicon"] = json.loads(lexicon_path.read_text(encoding="utf-8"))
            _cache["path"] = str(lexicon_path)
        except Exception as e:
            print(f"⚠️ 词库加载失败 {lexicon_path}: {e}")
            return {"version": "0", "genres": {}}
    return _cache["lexicon"]


def get_genre_filter(genre: str, lexicon_path: Path = DEFAULT_LEXICON_PATH) -> tuple[re.Pattern | None, re.Pattern | None]:
    """根据题材获取 positive / negative regex 模式。

    Returns:
        (positive_pattern, negative_pattern)
        - positive_pattern: 命中即保留（None = 不过滤）
        - negative_pattern: 命中即拒绝（None = 不过滤）
    """
    lex = load_genre_lexicon(lexicon_path)
    genres = lex.get("genres", {})
    if genre not in genres:
        return None, None

    g = genres[genre]
    pos_list = [p for p in g.get("positive", []) if p and not p.startswith("TODO")]
    neg_list = [p for p in g.get("negative", []) if p and not p.startswith("TODO")]

    pos_pat = re.compile("|".join(re.escape(p) for p in pos_list)) if pos_list else None
    neg_pat = re.compile("|".join(re.escape(p) for p in neg_list)) if neg_list else None
    return pos_pat, neg_pat


def get_project_genre(project_spec_path: Path) -> str:
    """从 project_spec.json 读 genre 字段。无则用默认。"""
    if not project_spec_path.exists():
        return DEFAULT_GENRE
    try:
        spec = json.loads(project_spec_path.read_text(encoding="utf-8"))
        return spec.get("genre_code", DEFAULT_GENRE)
    except Exception:
        return DEFAULT_GENRE


if __name__ == "__main__":
    # 简单自测
    lex = load_genre_lexicon()
    print(f"词库版本: {lex.get('version')}")
    print(f"题材数: {len(lex.get('genres', {}))}")
    for code, g in lex.get("genres", {}).items():
        n_pos = len([p for p in g.get("positive", []) if not p.startswith("TODO")])
        n_neg = len([p for p in g.get("negative", []) if not p.startswith("TODO")])
        print(f"  {code} ({g.get('label')}): positive={n_pos} negative={n_neg}")
