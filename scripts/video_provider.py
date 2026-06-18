"""视频生成 provider (wan2.2-i2v-flash via DashScope HTTP, v3.0 默认)

8 个关键参数(从官方 legacy 文档 https://help.aliyun.com/zh/model-studio/legacy-image-to-video-api-reference 拼出):
  1. URL 4 段: services/aigc/video-generation/video-synthesis
  2. Header X-DashScope-Async: enable
  3. (无 OssResourceResolve header — 公网/oss:// URL 默认支持)
  4. input.img_url: 公网URL / oss:// URL / base64
  5. input.prompt 在 input 里
  6. (无 function 字段)
  7. parameters: resolution / duration / prompt_extend (无 ratio/seed)
  8. model 顶层: "wan2.6-i2v"
"""
import os
import time
import json
import requests
from typing import Optional, Dict, Any
from pathlib import Path


API_BASE = "https://dashscope.aliyuncs.com/api/v1"
SUBMIT_URL = f"{API_BASE}/services/aigc/video-generation/video-synthesis"
TASK_URL = f"{API_BASE}/tasks"


class VideoProvider:
    """wan2.7-i2v provider,异步任务 + OSS 资源服务端解析."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("DASHSCOPE_API_KEY")
        if not self.api_key:
            raise ValueError("DASHSCOPE_API_KEY 未设置")

    def _get_upload_cert(self, model: str) -> Dict[str, Any]:
        """拿 upload policy + signature."""
        r = requests.get(
            f"{API_BASE}/uploads",
            params={"action": "getPolicy", "model": model},
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=30,
        )
        r.raise_for_status()
        return r.json().get("data", r.json())

    def upload_image(self, local_path: str, model: str = "wan2.2-i2v-flash") -> str:
        """上传本地图片到 OSS 私有 bucket,返回 oss:// URL.
        格式: oss://{upload_dir}/{filename} (不带 bucket,不带 endpoint)
        """
        cert = self._get_upload_cert(model)
        key = f"{cert['upload_dir']}/{os.path.basename(local_path)}"
        with open(local_path, "rb") as f:
            form = {
                "OSSAccessKeyId": cert["oss_access_key_id"],
                "Signature": cert["signature"],
                "policy": cert["policy"],
                "key": key,
                "x-oss-object-acl": cert["x_oss_object_acl"],
                "x-oss-forbid-overwrite": cert["x_oss_forbid_overwrite"],
                "success_action_status": "200",
            }
            r = requests.post(
                cert["upload_host"],
                data=form,
                files={"file": (os.path.basename(local_path), f)},
                timeout=120,
            )
        r.raise_for_status()
        # 关键:oss:// URL 只带 key,不带 bucket
        return f"oss://{key}"

    def submit(
        self,
        oss_url: str,
        prompt: str,
        *,
        model: str = "wan2.2-i2v-flash",
        duration: int = 5,
        resolution: str = "720P",
        ratio: str = "16:9",
        seed: Optional[int] = None,
    ) -> str:
        """提交异步任务,返回 task_id.
        wan2.2-i2v-flash 参数(legacy 通道):
        - input.img_url (支持 oss:// URL, base64, 公网URL)
        - input.prompt (≤1500 字符)
        - parameters: resolution / duration / prompt_extend (无 ratio/seed)
        """
        body: Dict[str, Any] = {
            "model": model,
            "input": {
                "img_url": oss_url,
                "prompt": prompt,
            },
            "parameters": {
                "duration": duration,
                "resolution": resolution,
                "prompt_extend": True,
            },
        }

        r = requests.post(
            SUBMIT_URL,
            json=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "X-DashScope-Async": "enable",
                "X-DashScope-OssResourceResolve": "enable",
            },
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
        return data["output"]["task_id"]

    def poll(self, task_id: str, *, max_polls: int = 60, interval: float = 5.0) -> Dict[str, Any]:
        """轮询任务直到 SUCCEEDED / FAILED / CANCELED,返回完整 output dict."""
        for i in range(max_polls):
            r = requests.get(
                f"{TASK_URL}/{task_id}",
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
            status = data.get("output", {}).get("task_status", "?")
            if status in ("SUCCEEDED", "FAILED", "CANCELED"):
                return data
            time.sleep(interval)
        raise TimeoutError(f"task {task_id} not finished after {max_polls * interval}s")

    def generate(
        self,
        image_path: str,
        prompt: str,
        *,
        model: str = "wan2.2-i2v-flash",
        duration: int = 5,
        resolution: str = "720P",
        ratio: str = "16:9",
        seed: Optional[int] = None,
    ) -> Dict[str, Any]:
        """一键: 上传图片 + 提交任务 + 轮询,返回最终 response dict.
        复用 SDK 的 check_and_upload_local 处理上传(它返回正确的 oss:// 格式)。
        """
        import logging
        logging.getLogger("dashscope").setLevel(logging.WARNING)
        from dashscope.utils.oss_utils import check_and_upload_local
        is_upload, oss_url, _ = check_and_upload_local(
            model=model,
            content=os.path.abspath(image_path),
            api_key=self.api_key,
        )
        if not is_upload:
            raise RuntimeError(f"OSS 上传失败: {image_path}")
        task_id = self.submit(
            oss_url, prompt,
            model=model, duration=duration, resolution=resolution, ratio=ratio, seed=seed,
        )
        return self.poll(task_id)

    def download_video(self, video_url: str, save_path: str) -> str:
        """下载生成的视频到本地."""
        r = requests.get(video_url, stream=True, timeout=300)
        r.raise_for_status()
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        with open(save_path, "wb") as f:
            for chunk in r.iter_content(8192):
                f.write(chunk)
        return save_path


if __name__ == "__main__":
    # smoke test
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    provider = VideoProvider()
    test_img = "examples/demo_ep01/assets/shot/SH01_01/visual_v003.png"
    prompt = "镜头从角色背后缓推向前,角色转头看向镜头,表情从疑惑转为微笑,光线从背光转为正面柔光,保持角色面部特征和服装一致,电影感运镜,16:9构图"
    print(f"开始: {test_img}")
    result = provider.generate(test_img, prompt, duration=5, resolution="720P", ratio="16:9", seed=12345)
    output = result.get("output", {})
    if output.get("task_status") == "SUCCEEDED":
        url = output["video_url"]
        print(f"✓ 成功: {url[:120]}...")
        out_path = provider.download_video(url, "output/video_test/_smoke.mp4")
        print(f"  下载到: {out_path}")
    else:
        print(f"✗ 失败: {output}")
