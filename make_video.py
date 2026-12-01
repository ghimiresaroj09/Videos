#!/usr/bin/env python3
"""Render a short, silent-visual product film from the supplied bunny bootie photos.

Run: python make_video.py
Requires Pillow and imageio-ffmpeg.
"""
from pathlib import Path
import math
import subprocess
import wave
import tempfile

from PIL import Image, ImageEnhance, ImageFilter
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
OUTPUT = ROOT / "bunny-booties-film.mp4"
W, H, FPS = 1280, 720, 24
DURATION = 18.0

FILES = {
    "lay": ASSETS / "933295770_1813353996625242_4558673398499504438_n.jpg",
    "detail": ASSETS / "931970753_2603443276826655_4259104971558728055_n.jpg",
    "front": ASSETS / "933332918_1489488269914503_4051706174725672862_n.jpg",
    "angle": ASSETS / "935833782_1140602575442070_8357717529512869759_n.jpg",
    "front_alt": ASSETS / "936661329_1170865575857508_308404829470735885_n.jpg",
}
PHOTOS = {name: Image.open(path).convert("RGB") for name, path in FILES.items()}


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def fit_cover(im, box, zoom=1.0, pan=(0.5, 0.5)):
    """Scale/crop an image to fill the output, with normalized pan and zoom."""
    bw, bh = box
    iw, ih = im.size
    scale = max(bw / iw, bh / ih) * zoom
    sw, sh = max(bw, round(iw * scale)), max(bh, round(ih * scale))
    scaled = im.resize((sw, sh), Image.Resampling.LANCZOS)
    dx = max(0, sw - bw)
    dy = max(0, sh - bh)
    left = round(dx * max(0.0, min(1.0, pan[0])))
    top = round(dy * max(0.0, min(1.0, pan[1])))
    return scaled.crop((left, top, left + bw, top + bh))


def portrait_stage(im, zoom=1.0, pan_y=0.5):
    """Trim excess studio headroom, then keep the full product visible on a soft photo backdrop."""
    # These portraits leave substantial empty space above the booties. Trimming only that
    # negative space lets the pair read clearly in widescreen while preserving every edge.
    product_view = im.crop((0, int(im.height * 0.245), im.width, int(im.height * 0.925)))
    bg = fit_cover(im, (W, H), zoom=1.05, pan=(0.5, pan_y)).filter(ImageFilter.GaussianBlur(34))
    bg = ImageEnhance.Brightness(bg).enhance(0.78)
    # A very subtle warm tint in the negative space, without changing the product photo.
    wash = Image.new("RGB", (W, H), (222, 174, 157))
    bg = Image.blend(bg, wash, 0.12)
    # Contain the cropped portrait so ears, soles, and the silhouette are never cut off.
    scale = min((W * 0.88) / product_view.width, (H * 0.94) / product_view.height) * zoom
    fw, fh = round(product_view.width * scale), round(product_view.height * scale)
    fg = product_view.resize((fw, fh), Image.Resampling.LANCZOS)
    x = (W - fw) // 2
    y = round((H - fh) * (0.5 + (pan_y - 0.5) * 0.18))
    y = max(0, min(H - fh, y))
    bg.paste(fg, (x, y))
    return bg


def warm_finish(im):
    # Soft filmic finish, retaining natural pinks and cream wool.
    im = ImageEnhance.Color(im).enhance(1.035)
    im = ImageEnhance.Contrast(im).enhance(1.025)
    return im


def hero(t):
    p = smooth(t / 6.0)
    return fit_cover(PHOTOS["lay"], (W, H), zoom=1.025 + 0.105 * p,
                     pan=(0.45 + 0.10 * p, 0.53 - 0.035 * p))


def macro(t):
    # Three close, slow camera passes: embroidered muzzle, felt/blanket-stitch ears,
    # then the hand-sewn sole and tiny pom-pom. Crops stay on the original product.
    parts = [
        (0.0, 2.25, PHOTOS["lay"], (1060, 520, 2260, 1195)),
        (2.25, 4.15, PHOTOS["lay"], (790, 250, 1990, 925)),
        (4.15, 6.0, PHOTOS["lay"], (100, 800, 1300, 1475)),  # pom-pom, heel, and sole seam
    ]
    idx = 0 if t < 2.25 else (1 if t < 4.15 else 2)
    a, b, im, rect = parts[idx]
    u = smooth((t - a) / (b - a))
    crop = im.crop(rect)
    return fit_cover(crop, (W, H), zoom=1.015 + 0.045 * u,
                     pan=(0.43 + 0.14 * u, 0.48 + 0.04 * u))


def finale(t):
    if t < 3.0:
        u = smooth(t / 3.0)
        return portrait_stage(PHOTOS["angle"], zoom=1.0 + 0.045 * u, pan_y=0.52 - .04 * u)
    u = smooth((t - 3.0) / 3.0)
    return portrait_stage(PHOTOS["front"], zoom=1.0 + 0.035 * u, pan_y=0.5 + .02 * u)


SCENES = [(0.0, 6.0, hero), (6.0, 12.0, macro), (12.0, 18.0, finale)]
TRANSITION = 0.48


def frame_at(t):
    scene_index = min(2, int(t // 6.0))
    start, end, render = SCENES[scene_index]
    local = t - start
    current = render(local)
    # Gentle optical dissolves, no titles or graphic overlays.
    if scene_index < 2 and t >= end - TRANSITION:
        _, next_end, next_render = SCENES[scene_index + 1]
        next_frame = next_render(t - end)
        alpha = smooth((t - (end - TRANSITION)) / TRANSITION)
        current = Image.blend(current, next_frame, alpha)
    if t < 0.48:
        current = Image.blend(Image.new("RGB", (W, H), (224, 183, 166)), current, smooth(t / 0.48))
    if t > DURATION - 0.55:
        current = Image.blend(current, Image.new("RGB", (W, H), (224, 183, 166)), smooth((t - (DURATION - 0.55)) / 0.55))
    return warm_finish(current)


def create_audio(path):
    """Make a discreet, voice-free ambient bed with a few soft bell/piano-like notes."""
    rate = 24000
    samples = int(rate * DURATION)
    # A warm, sparse harmonic bed; note envelopes are deliberately soft and short.
    notes = [(0.45, 261.63), (3.2, 329.63), (6.1, 392.00),
             (9.5, 329.63), (12.2, 293.66), (15.4, 261.63)]
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        buf = bytearray()
        for n in range(samples):
            tm = n / rate
            # Extremely quiet air-like room tone.
            val = 0.010 * math.sin(2 * math.pi * 110 * tm) + 0.004 * math.sin(2 * math.pi * 164.81 * tm)
            for onset, freq in notes:
                age = tm - onset
                if 0 <= age < 2.3:
                    env = (1 - math.exp(-age * 38)) * math.exp(-age * 1.75)
                    val += env * (0.036 * math.sin(2 * math.pi * freq * age)
                                  + 0.009 * math.sin(2 * math.pi * freq * 2.01 * age)
                                  + 0.0025 * math.sin(2 * math.pi * freq * 3.0 * age))
            fade_in = min(1.0, tm / 1.0)
            fade_out = min(1.0, (DURATION - tm) / 1.4)
            val *= max(0.0, min(fade_in, fade_out))
            sample = max(-32767, min(32767, int(val * 32767)))
            buf.extend(sample.to_bytes(2, "little", signed=True))
            buf.extend(int(sample * 0.96).to_bytes(2, "little", signed=True))
            if len(buf) >= 65536:
                wav.writeframesraw(buf)
                buf.clear()
        if buf:
            wav.writeframesraw(buf)


def main():
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(prefix="bunny-film-") as tmp:
        audio = Path(tmp) / "ambient.wav"
        create_audio(audio)
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(FPS), "-i", "-", "-i", str(audio),
               "-map", "0:v:0", "-map", "1:a:0", "-t", str(DURATION),
               "-c:v", "libx264", "-preset", "medium", "-crf", "19",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
               "-movflags", "+faststart", str(OUTPUT)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for i in range(round(DURATION * FPS)):
                frame = frame_at(i / FPS)
                proc.stdin.write(frame.tobytes())
                if i % (FPS * 3) == 0:
                    print(f"Rendering {i / FPS:05.1f}s / {DURATION:.0f}s", flush=True)
        finally:
            proc.stdin.close()
        result = proc.wait()
        if result:
            raise SystemExit(f"ffmpeg encoding failed ({result})")
    print(f"Created {OUTPUT} ({OUTPUT.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
