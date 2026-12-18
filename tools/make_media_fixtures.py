#!/usr/bin/env python3
"""Generate the synthetic WS-6 media fixtures corpus.

All fixtures are synthetic (drawn gradients/shapes/text, sine tones,
ffmpeg test patterns). No personal data, no real photos.
Run: python3 tools/make_media_fixtures.py
Output: tests/media/fixtures/
"""
import math, struct, subprocess, sys, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "media" / "fixtures"
OUT.mkdir(parents=True, exist_ok=True)

def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()

def scene(w, h, label):
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        t = y / max(h - 1, 1)
        r = int(30 + 120 * t); g = int(20 + 60 * (1 - t)); b = int(80 + 140 * (1 - t))
        for x in range(w):
            px[x, y] = (r, g, b)
    d = ImageDraw.Draw(img)
    cx, cy = w // 2, h // 2
    rad = max(min(w, h) // 4, 4)
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(240, 200, 60))
    d.rectangle([w // 8, h * 3 // 4, w * 7 // 8, h * 7 // 8], fill=(60, 140, 80))
    d.polygon([(w // 4, h // 3), (w // 2, h // 6), (w * 3 // 4, h // 3)], fill=(200, 80, 60))
    if min(w, h) >= 32:
        f = font(max(24, min(w, h) // 8))
        try:
            bbox = d.textbbox((0, 0), label, font=f)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        except Exception:
            tw, th = w // 2, 30
        d.text(((w - tw) / 2, h * 0.08), label, fill=(255, 255, 255), font=f)
    return img

def save(img, name, **kw):
    p = OUT / name
    img.save(p, **kw)
    print(f"wrote {name} {img.size}")

def main():
    save(scene(900, 1600, "PORTRAIT"), "portrait.jpg", quality=90)
    save(scene(900, 1600, "PORTRAIT"), "portrait.png")
    save(scene(1600, 900, "LANDSCAPE"), "landscape.jpg", quality=90)
    save(scene(4000, 800, "PANORAMA"), "panorama.jpg", quality=90)
    save(scene(800, 800, "SQUARE"), "square.png")
    save(scene(16, 16, ""), "tiny.png")
    # audio wav: 2s 440Hz sine, 22050 Hz mono 16-bit
    rate, dur, freq = 22050, 2, 440
    frames = b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(rate * dur))
    wav_path = OUT / "audio_tone.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(rate); wf.writeframes(frames)
    print("wrote audio_tone.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav_path), str(OUT / "audio_tone.mp3")], check=True)
    print("wrote audio_tone.mp3")
    for name, size in (("video_landscape.mp4", "640x360"), ("video_portrait.mp4", "360x640")):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=10:duration=3", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(OUT / name)], check=True)
        print(f"wrote {name} {size}")
    data = (OUT / "landscape.jpg").read_bytes()[:200]
    (OUT / "corrupt.jpg").write_bytes(data)
    print("wrote corrupt.jpg (first 200 bytes of landscape.jpg)")

if __name__ == "__main__":
    sys.exit(main())
