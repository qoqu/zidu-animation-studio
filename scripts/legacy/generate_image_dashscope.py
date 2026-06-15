#!/usr/bin/env python3
"""
DashScope (BaiLian) WANX Image Generation Script
Compatible with async task API for wanx2.1-t2i-turbo and wanx2.1-t2i-plus

Usage:
    $env:OPENAI_API_KEY = "your-key"
    python generate_image_dashscope.py --prompt-file prompt.txt --output result.png
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import ssl
import time
import urllib.request
from pathlib import Path
from urllib.error import HTTPError


def read_prompt(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.strip().startswith("approved_assets:")]
    return "\n".join(lines).strip()


def create_task(api_key: str, prompt: str, model: str, size: str, n: int = 1) -> dict:
    """Create async task and return task info."""
    url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis"
    payload = {
        "model": model,
        "input": {"prompt": prompt},
        "parameters": {"size": size, "n": n}
    }
    data = json.dumps(payload).encode("utf-8")
    
    ctx = ssl._create_unverified_context()
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable"
    })
    
    with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
        return json.loads(resp.read())


def poll_task(api_key: str, task_id: str, interval: int = 5, max_polls: int = 30) -> dict:
    """Poll task until complete or failed."""
    ctx = ssl._create_unverified_context()
    url = f"https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"
    
    for i in range(max_polls):
        time.sleep(interval)
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key}"})
        with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
            body = json.loads(resp.read())
        
        status = body.get("output", {}).get("task_status")
        print(f"  Poll #{i+1}: {status}", flush=True)
        
        if status == "SUCCEEDED":
            return body
        elif status in ("FAILED", "CANCELED"):
            msg = body.get("output", {}).get("message", "")
            raise RuntimeError(f"Task failed: {status} - {msg}")
    
    raise TimeoutError(f"Task not complete after {max_polls} polls")


def download_image(url: str, output_path: Path) -> None:
    """Download image from URL to file."""
    ctx = ssl._create_unverified_context()
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
        output_path.write_bytes(resp.read())


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate image using DashScope WANX API")
    parser.add_argument("--prompt-file", type=Path, required=True, help="Path to prompt text file")
    parser.add_argument("--output", type=Path, required=True, help="Output image path")
    parser.add_argument("--model", default="wanx2.1-t2i-turbo", help="Model name")
    parser.add_argument("--size", default="1280*720", help="Image size (WIDTH*HEIGHT, e.g., 1280*720)")
    parser.add_argument("--n", type=int, default=1, help="Number of images")
    parser.add_argument("--poll-interval", type=int, default=5, help="Seconds between polls")
    parser.add_argument("--max-polls", type=int, default=30, help="Max poll attempts")
    
    args = parser.parse_args()
    
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("ERROR: OPENAI_API_KEY environment variable not set")
        return 1
    
    if not args.prompt_file.exists():
        print(f"ERROR: Prompt file not found: {args.prompt_file}")
        return 1
    
    prompt = read_prompt(args.prompt_file)
    print(f"Prompt: {prompt[:80]}...")
    print(f"Model: {args.model}, Size: {args.size}")
    
    try:
        print("Creating task...")
        create_resp = create_task(api_key, prompt, args.model, args.size, args.n)
        task_id = create_resp["output"]["task_id"]
        print(f"Task ID: {task_id}")
        
        print("Polling for result...")
        result = poll_task(api_key, task_id, args.poll_interval, args.max_polls)
        
        results = result["output"].get("results", [])
        if not results:
            print("ERROR: No results in task response")
            return 1
        
        # Download first image
        img_url = results[0].get("url")
        if not img_url:
            print("ERROR: No URL in result")
            return 1
        
        print(f"Downloading to {args.output}...")
        download_image(img_url, args.output)
        print(f"Success: {args.output} ({args.output.stat().st_size / 1024:.1f} KB)")
        
        # Save metadata
        meta_path = args.output.with_suffix(".json")
        meta = {
            "provider": "dashscope_wanx",
            "model": args.model,
            "size": args.size,
            "task_id": task_id,
            "prompt": prompt,
            "image_url": img_url
        }
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Metadata: {meta_path}")
        
        return 0
        
    except HTTPError as e:
        err_body = e.read().decode() if hasattr(e, "read") else str(e)
        print(f"HTTP Error {e.code}: {err_body[:500]}")
        return 1
    except Exception as e:
        print(f"Error: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
