# mock_openai_llm.py — mock OpenAI 兼容 LLM server
# 验证 custom_http.doLLMChat 路径: 监听 :8081, 接受 POST /v1/chat/completions
# 路由策略: 根据 prompt 字符 hash 轮询 6 个 stage 的 mock 输出
# Stage 0: segments (含 climax_point + hook)
# Stage 0.5: episode_plans (含 beats + emotion_intensity + core_conflict)
# Stage 2 角色/场景/道具: assets 列表
# Stage 4: panels (含 camera + shots + duration + notes + dialogue)
import json
import sys
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io

# 强制 UTF-8 stdout
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

STAGE_ORDER = [
    "stage_0",
    "stage_0_5",
    "stage_2_characters",
    "stage_2_scenes",
    "stage_2_props",
    "stage_4",
]

def _stage0_payload():
    """Stage 0: novel chapter split"""
    return json.dumps({
        "segments": [
            {
                "id": "seg_1",
                "episode": 1,
                "title": "全篇",
                "text": "萧珩踏出玄冰宫。山门外大雪纷飞,他紧了紧领口,径直朝东面器道宗方向走去。一路上风雪扑面,玄冰宫的寒意始终缠绕在周身。萧珩握紧母亲遗留的玉简,心中默念: 器道宗,是我唯一的机会。",
                "char_count": 240,
                "climax_point": "[mock] 本集核心冲突点: 萧珩被逐出玄冰宫, 踏上器道宗求学之路 (1 个变量, 30-40字)。",
                "hook": "[mock] 本集结尾钩子: 器道宗山门紧闭 (1 句话, ≤20字, 制造悬念)。"
            }
        ],
        "total_episodes": 1,
        "total_chars": 240,
        "_mock": True
    }, ensure_ascii=False)

def _stage05_payload():
    """Stage 0.5: episode plan with beats"""
    return json.dumps({
        "episode_plans": [
            {
                "episode": 1,
                "title": "[mock] 第1集",
                "beats": [
                    {"label": "setup", "text": "[mock] 开篇铺陈角色与情境: 萧珩被逐出玄冰宫, 大雪纷飞", "char_count": 28},
                    {"label": "confrontation", "text": "[mock] 核心冲突爆发, 人物立场对立: 萧珩到器道宗山门紧闭, 守门弟子冷眼", "char_count": 36},
                    {"label": "climax", "text": "[mock] 高潮或钩子落地: 萧珩展示母亲遗留玉简, 守门弟子态度转变", "char_count": 32}
                ],
                "emotion_intensity": 5,
                "core_conflict": "[mock] 萧珩身份未明, 需凭实力进入器道宗"
            }
        ],
        "total_episodes": 1,
        "_mock": True
    }, ensure_ascii=False)

def _stage2_payload(asset_class):
    """Stage 2: extract characters / scenes / props"""
    if asset_class == "characters":
        items = [
            {"asset_id": "C01", "name": "萧珩", "role": "主角", "appearance": "[mock] 17岁少年, 黑发束冠, 青色道袍", "personality": "沉默坚毅"},
            {"asset_id": "C02", "name": "柳如烟", "role": "女主", "appearance": "[mock] 16岁少女, 银发披肩, 玄冰宫宫装", "personality": "聪慧冷静"}
        ]
    elif asset_class == "scenes":
        items = [
            {"asset_id": "S01", "name": "玄冰宫山门", "setting": "[mock] 雪山之巅, 白玉牌坊, 寒风凛冽", "mood": "庄严冷峻"},
            {"asset_id": "S02", "name": "器道宗山门", "setting": "[mock] 群山环抱, 古朴石门, 雾气缭绕", "mood": "神秘庄严"}
        ]
    else:  # props
        items = [
            {"asset_id": "P01", "name": "留音玉简", "description": "[mock] 萧珩母亲遗留, 通体碧绿, 记录功法口诀", "importance": "主线道具"},
            {"asset_id": "P02", "name": "器道宗残片", "description": "[mock] 玉简一角的碎片, 刻有远古符文", "importance": "伏笔道具"}
        ]
    return json.dumps({
        "assets": items,
        "asset_class": asset_class,
        "total": len(items),
        "_mock": True
    }, ensure_ascii=False)

def _stage4_payload():
    """Stage 4: storyboard panels"""
    return json.dumps({
        "panels": [
            {
                "id": "panel_1",
                "episode": 1,
                "scene": "玄冰宫山门",
                "camera": "[mock] 远景俯拍, 萧珩背影在风雪中走向镜头",
                "shots": ["远景", "中景", "特写"],
                "duration": 5.0,
                "notes": "[mock] 雪越下越大, 萧珩的脚步越来越坚定",
                "dialogue": "萧珩: (沉声) 玄冰宫的账, 迟早要算。"
            },
            {
                "id": "panel_2",
                "episode": 1,
                "scene": "器道宗山门",
                "camera": "[mock] 中景, 萧珩抬头看紧闭的石门",
                "shots": ["中景", "近景"],
                "duration": 4.0,
                "notes": "[mock] 守门弟子冷眼, 萧珩不卑不亢",
                "dialogue": "守门弟子: 来者何人? 萧珩: 散修萧珩, 求入器道宗。"
            }
        ],
        "total_panels": 2,
        "_mock": True
    }, ensure_ascii=False)

def build_response(stage):
    if stage == "stage_0":
        content = _stage0_payload()
    elif stage == "stage_0_5":
        content = _stage05_payload()
    elif stage == "stage_2_characters":
        content = _stage2_payload("characters")
    elif stage == "stage_2_scenes":
        content = _stage2_payload("scenes")
    elif stage == "stage_2_props":
        content = _stage2_payload("props")
    elif stage == "stage_4":
        content = _stage4_payload()
    else:
        content = _stage0_payload()
    return {
        "id": f"mock-{stage}",
        "object": "chat.completion",
        "created": 1700000000,
        "model": "mock-chat",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": content
                },
                "finish_reason": "stop"
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 200, "total_tokens": 300}
    }

def route_stage(messages):
    """Route based on user + system prompt content."""
    user_text = ""
    sys_text = ""
    for m in messages:
        if m.get('role') == 'user':
            user_text = m.get('content', '')
        elif m.get('role') == 'system':
            sys_text += m.get('content', '')
    t = user_text.strip()
    # Stage 2: system prompt contains "asset_id" (most reliable signal in raw bytes)
    if 'asset_id' in sys_text:
        if 'P01' in sys_text:
            return "stage_2_props"
        if 'S01' in sys_text or 'scene' in sys_text.lower() or '场景' in sys_text:
            return "stage_2_scenes"
        if 'C01' in sys_text or 'character' in sys_text.lower() or '角色' in sys_text:
            return "stage_2_characters"
        return "stage_2_characters"
    # Stage 0.5: user prompt contains segments JSON
    if t.startswith("{") and '"segments"' in t[:200]:
        return "stage_0_5"
    if '"segments"' in t[:400]:
        return "stage_0_5"
    # Stage 2 fallback: user prompt is short (asset extraction) vs full novel
    # (removed: len<1000 fallback breaks Stage 0 with short test source_text)
    # Stage 4: user prompt contains panels/storyboard
    # Stage 4: system prompt contains "panels" (user prompt is episode info, not panels keyword)
    if "panels" in sys_text or "storyboard" in sys_text.lower() or "shot_index" in sys_text:
        return "stage_4"
    # 兜底: 选 stage 0
    return "stage_0"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        sys.stdout.write("[mock-llm] " + (format % args) + "\n")
        sys.stdout.flush()

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length)
        try:
            req = json.loads(body.decode('utf-8'))
        except Exception:
            req = {}
        messages = req.get('messages', [])
        stage = route_stage(messages)
        sys.stdout.write(f"[mock-llm] POST {self.path} | model={req.get('model')} | stage={stage} | msgs={len(messages)}\n")
        sys.stdout.flush()
        if "/v1/chat/completions" in self.path:
            resp = build_response(stage)
            payload = json.dumps(resp, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    port = 8081
    httpd = HTTPServer(("127.0.0.1", port), Handler)
    sys.stdout.write(f"[mock-llm] listening on :{port}\n")
    sys.stdout.flush()
    httpd.serve_forever()
