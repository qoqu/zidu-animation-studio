from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen


ALLOWED_16_9_SIZES = {"1536x864", "2048x1152"}


def read_prompt(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.strip().startswith("approved_assets:")]
    return "\n".join(lines).strip()


def resolve_project_path(project: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return project / path


def image_mime_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if suffix == ".webp":
        return "image/webp"
    return "image/png"


def encode_image(path: Path) -> str:
    if not path.exists():
        raise SystemExit(f"reference image missing: {path}")
    return base64.b64encode(path.read_bytes()).decode("ascii")


def encode_image_data_url(path: Path) -> str:
    return f"data:{image_mime_type(path)};base64,{encode_image(path)}"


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
                raise SystemExit(f"image edit failed: HTTP {resp.status_code}: {resp.text[:500]}")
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


def write_sidecar(output: Path, args: argparse.Namespace, references: list[Path], payload: dict, image: bytes) -> None:
    sidecar = output.with_suffix(output.suffix + ".meta.json")
    metadata = {
        "schema_version": "1.0.0",
        "provider": "openai_compatible",
        "endpoint": "/images/edits",
        "model": args.model,
        "base_url": args.base_url,
        "size": args.size,
        "upscale": args.upscale,
        "reference_images_required": True,
        "reference_images_used": bool(references),
        "actual_payload_type": "image_edit_with_references" if references else "text_to_image_only",
        "reference_image_count": len(references),
        "reference_images": [str(path) for path in references],
        "output_file": str(output),
        "output_bytes": len(image),
        "request_fields": sorted(payload.keys()),
    }
    sidecar.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate one image via an OpenAI-compatible images/edits endpoint with reference images.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--prompt-file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--reference-image", action="append", default=[], help="Repeatable. Path relative to project or absolute.")
    parser.add_argument("--model", default=os.environ.get("IMAGE_EDIT_MODEL", os.environ.get("IMAGE_MODEL", "gpt-image-2-pro")))
    parser.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    parser.add_argument("--size", default="1536x864", help="Must be 16:9 unless --allow-non-16-9 is set.")
    parser.add_argument("--upscale", default="")
    parser.add_argument("--quality", default="")
    parser.add_argument("--response-format", default="")
    parser.add_argument(
        "--reference-format",
        choices=["image_base64_array", "images_image_url_array", "images_image_url_object_array"],
        default="image_base64_array",
        help="Reference image payload shape. Use images_image_url_array when a provider requires images[].image_url.",
    )
    parser.add_argument("--timeout", type=int, default=420)
    parser.add_argument("--trust-env", action="store_true", help="Use proxy settings from environment.")
    parser.add_argument("--allow-non-16-9", action="store_true", help="Only use when the project explicitly overrides the 16:9 policy.")
    args = parser.parse_args()

    if args.size not in ALLOWED_16_9_SIZES and not args.allow_non_16_9:
        raise SystemExit(f"size must be 16:9 ({', '.join(sorted(ALLOWED_16_9_SIZES))}); got {args.size}")

    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY missing")
    if not args.reference_image:
        raise SystemExit("at least one --reference-image is required for images/edits asset binding")

    project = Path(args.project)
    prompt = read_prompt(project / args.prompt_file)
    references = [resolve_project_path(project, value) for value in args.reference_image]
    endpoint = urljoin(args.base_url.rstrip("/") + "/", "images/edits")
    payload = {
        "model": args.model,
        "prompt": prompt,
        "size": args.size,
        "n": 1,
    }
    if args.reference_format == "image_base64_array":
        payload["image"] = [encode_image(path) for path in references]
    elif args.reference_format == "images_image_url_array":
        payload["images"] = [{"image_url": encode_image_data_url(path)} for path in references]
    elif args.reference_format == "images_image_url_object_array":
        payload["images"] = [{"image_url": {"url": encode_image_data_url(path)}} for path in references]
    if args.upscale:
        payload["upscale"] = args.upscale
    if args.quality:
        payload["quality"] = args.quality
    if args.response_format:
        payload["response_format"] = args.response_format

    try:
        response = request_json(endpoint, key, payload, args.timeout, args.trust_env)
    except Exception as exc:
        raise SystemExit(f"image edit failed: {type(exc).__name__}: {exc}") from exc

    image = extract_image(response, args.base_url, args.timeout)
    ext = image_extension(image)
    output = project / args.output
    if output.suffix.lower() != ext and ext != ".bin":
        output = output.with_suffix(ext)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(image)
    write_sidecar(output, args, references, payload, image)
    print(f"SAVED {output}")
    print(f"META {output.with_suffix(output.suffix + '.meta.json')}")
    print(f"FORMAT {ext.lstrip('.')}")
    print(f"BYTES {len(image)}")
    print(f"REFERENCE_IMAGES_USED {bool(references)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
