"""Draws the Jarvis orb icon (same fibonacci-sphere look as the face) into face/icon.png, face/favicon.ico and jarvis.ico."""
import math
import os
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
S = 512
N = 90


def draw():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((8, 8, S - 8, S - 8), fill=(6, 10, 20, 255))                       # dark disc
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((90, 90, S - 90, S - 90), fill=(94, 234, 212, 70))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(40)))
    gold, pts = math.pi * (3 - math.sqrt(5)), []
    tilt = 0.45
    for i in range(N):
        y = 1 - (i / (N - 1)) * 2
        r = math.sqrt(1 - y * y)
        t = gold * i + 0.6
        x, z = math.cos(t) * r, math.sin(t) * r
        y, z = y * math.cos(tilt) - z * math.sin(tilt), y * math.sin(tilt) + z * math.cos(tilt)
        pts.append((x, y, z))
    R, c = S * 0.36, S / 2
    proj = [(c + x * R, c + y * R, z) for x, y, z in pts]
    for i, a in enumerate(pts):                                                   # neuron links to 2 nearest
        near = sorted(range(N), key=lambda j: sum((a[k] - pts[j][k]) ** 2 for k in range(3)))[1:3]
        for j in near:
            depth = (proj[i][2] + proj[j][2]) / 2
            alpha = int(60 + 90 * (depth + 1) / 2)
            d.line((proj[i][0], proj[i][1], proj[j][0], proj[j][1]), fill=(103, 232, 249, alpha), width=3)
    for x, y, z in sorted(proj, key=lambda p: p[2]):
        k = (z + 1) / 2
        rad = 4 + 7 * k
        col = (int(94 + 60 * k), int(200 + 34 * k), int(212 + 37 * k), int(120 + 135 * k))
        d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=col)
    return img


img = draw()
img.save(os.path.join(HERE, "face", "icon.png"))
sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
img.save(os.path.join(HERE, "face", "favicon.ico"), sizes=sizes)
img.save(os.path.join(HERE, "jarvis.ico"), sizes=sizes)
print("icon written")
