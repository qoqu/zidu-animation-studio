"""生成 3 张不同色测试图"""
from PIL import Image, ImageDraw
import os
storage = r"D:\Desktop\zidu-animation-studio-v5\backend\data_v5\storage"
for name, color, label in [
    ("C01_v001.png", "#dc2626", "C01 v001\n3D 国风红"),
    ("C02_v001.png", "#0891b2", "C02 v001\n青花瓷蓝"),
    ("C03_v001.png", "#7c3aed", "C03 v001\n紫禁城紫"),
]:
    img = Image.new("RGB", (512, 288), color)
    draw = ImageDraw.Draw(img)
    draw.text((20, 100), label, fill="white")
    p = os.path.join(storage, name)
    img.save(p)
    print(f"wrote {name} ({os.path.getsize(p)} bytes)")
