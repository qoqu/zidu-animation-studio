from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen


def read_prompt(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.strip().startswith("approved_assets:")]
    return "\n".join(lines).strip()


def image_extension(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    return ".bin"


def request_json(url: str, key: str, payload: dict, timeout: int, trust_env: bool) -> dict:
    if not trust_env:
        try:
            import requests
        except ImportError:
            pass
        else:
            session = requests.Session()
            session.trust_env = False
            resp = session.post(
                url,
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=timeout,
            )
            if resp.status_code >= 400:
                raise SystemExit(f"image generation failed: HTTP {resp.status_code}: {resp.text[:500]}")
            return resp.json()

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8"))


def download_url(url: str, timeout: int) -> bytes:
    req = Request(url, headers={"User-Agent": "zidu-animation-studio/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def extract_image(data: dict, base_url: str, timeout: int) -> bytes:
    items = data.get("data") or []
    if not items:
        raise SystemExit("response has no data items")
    first = items[0]
    b64 = first.get("b64_json")
    if b64:
        return base64.b64decode(b64)
    url = first.get("url")
    if url:
        if url.startswith("data:image/"):
            _, encoded = url.split(",", 1)
            return base64.b64decode(encoded)
        absolute_url = urljoin(base_url.rstrip("/") + "/", url.lstrip("/"))
        return download_url(absolute_url, timeout)
    raise SystemExit("response item has neither b64_json nor url")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate one image via an OpenAI-compatible images/generations endpoint.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--prompt-file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--model", default=os.environ.get("IMAGE_MODEL", "gpt-image-2"))
    parser.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    parser.add_argument("--size", default="1536x864", help="Default is 16:9. Do not use 1:1 unless the project explicitly allows it.")
    parser.add_argument("--upscale", default="")
    parser.add_argument("--quality", default="")
    parser.add_argument("--response-format", default="")
    parser.add_argument("--timeout", type=int, default=420)
    parser.add_argument("--trust-env", action="store_true", help="Use proxy settings from environment.")
    args = parser.parse_args()

    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY missing")

    project = Path(args.project)
    prompt = read_prompt(project / args.prompt_file)
    endpoint = urljoin(args.base_url.rstrip("/") + "/", "images/generations")
    payload = {
        "model": args.model,
        "prompt": prompt,
        "size": args.size,
        "n": 1,
    }
    if args.upscale:
        payload["upscale"] = args.upscale
    if args.quality:
        payload["quality"] = args.quality
    if args.response_format:
        payload["response_format"] = args.response_format

    try:
        response = request_json(endpoint, key, payload, args.timeout, args.trust_env)
    except Exception as exc:
        raise SystemExit(f"image generation failed: {type(exc).__name__}: {exc}") from exc

    image = extract_image(response, args.base_url, args.timeout)
    ext = image_extension(image)
    output = project / args.output
    if output.suffix.lower() != ext and ext != ".bin":
        output = output.with_suffix(ext)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(image)
    print(f"SAVED {output}")
    print(f"FORMAT {ext.lstrip('.')}")
    print(f"BYTES {len(image)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
