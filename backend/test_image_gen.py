"""生成测试图片到 storage 验证静态服务"""
from PIL import Image, ImageDraw, ImageFont
import os

storage = r"D:\Desktop\zidu-animation-studio-v5\backend\data_v5\storage"
os.makedirs(storage, exist_ok=True)

# 生成 3 张测试图
for i, (name, color, label) in enumerate([
    ("C01_v001.png", "#dc2626", "C01 林晓琳\n3D 国风"),
    ("S01_v001.png", "#0891b2", "S01 沈家别墅\n16:9 全景"),
    ("P01_v001.png", "#7c3aed", "P01 麝香荷包\n道具基准"),
]):
    img = Image.new("RGB", (512, 288), color)
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 24)
    except Exception:
        font = ImageFont.load_default()
    draw.text((20, 100), label, fill="white", font=font)
    path = os.path.join(storage, name)
    img.save(path)
    print(f"wrote {path} ({os.path.getsize(path)} bytes)")
print("done")
