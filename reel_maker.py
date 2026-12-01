import json
import math
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TG_TEXT = "t.me/remixiyu"
IG_TEXT = "remixiyu"
CHANNEL_USERNAME = "@remixiyu"
CHANNEL_LINK = "https://t.me/remixiyu"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TG_LOGO_PATH = os.path.join(BASE_DIR, "tg_logo.png")
IG_LOGO_PATH = os.path.join(BASE_DIR, "ig_logo.png")
CHANNEL_LOGO_PATH = os.path.join(BASE_DIR, "channel_logo.png")
COVER_FALLBACK_PATH = os.path.join(BASE_DIR, "cover.png")

MAX_DURATION = 60
DEMO_DURATION = 40.0
WIDTH = 720
HEIGHT = 1280
FPS = 20

# تنظیمات خروجی اکولایزر خالی با پس‌زمینه مشکی مطلق (بهینه برای کانتینر و کپ‌کات)
EQ_ONLY_WIDTH = 720
EQ_ONLY_HEIGHT = 180
EQ_ONLY_FPS = 20

# تنظیمات ظاهری قالب ریلز
WM_TEXT_ALPHA = 180
WM_ICON_OPACITY = 0.94
CHANNEL_AVATAR_SIZE = 34
CHANNEL_AVATAR_OPACITY = 0.96

RANDOM_EQ_PALETTES = [
    ((255, 248, 238), (255, 195, 130)),
    ((242, 252, 255), (110, 220, 255)),
    ((255, 242, 248), (240, 145, 190)),
    ((245, 242, 255), (175, 140, 255)),
]


def _log(msg: str):
    print(f"[REEL_MAKER] {msg}", file=sys.stderr, flush=True)


def ensure_default_logos():
    if not os.path.exists(TG_LOGO_PATH):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((2, 2, 62, 62), fill=(36, 161, 222, 255))
        draw.polygon(
            [(16, 33), (48, 19), (41, 47), (31, 38), (26, 43), (26, 36)],
            fill=(255, 255, 255, 255),
        )
        img.save(TG_LOGO_PATH)

    if not os.path.exists(IG_LOGO_PATH):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((4, 4, 60, 60), radius=16, fill=(225, 48, 108, 255))
        draw.rounded_rectangle(
            (13, 13, 51, 51), radius=11, outline=(255, 255, 255, 255), width=4
        )
        draw.ellipse((23, 23, 41, 41), outline=(255, 255, 255, 255), width=4)
        draw.ellipse((43, 17, 47, 21), fill=(255, 255, 255, 255))
        img.save(IG_LOGO_PATH)


def apply_opacity(img: Image.Image, alpha_factor: float) -> Image.Image:
    rgba = img.convert("RGBA")
    r, g, b, a = rgba.split()
    a = a.point(lambda p: max(0, min(255, int(p * alpha_factor))))
    return Image.merge("RGBA", (r, g, b, a))


def load_wm_font(size: int = 14):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def build_channel_avatar(size: int = CHANNEL_AVATAR_SIZE, font_badge=None) -> Image.Image:
    src_path = None
    if os.path.exists(CHANNEL_LOGO_PATH):
        src_path = CHANNEL_LOGO_PATH
    elif os.path.exists(COVER_FALLBACK_PATH):
        src_path = COVER_FALLBACK_PATH

    if src_path:
        try:
            raw = Image.open(src_path).convert("RGBA")
            w, h = raw.size
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            cropped = raw.crop((left, top, left + side, top + side)).resize(
                (size, size), Image.Resampling.LANCZOS
            )

            mask = Image.new("L", (size, size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)

            avatar = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            avatar.paste(cropped, (0, 0), mask)
            ImageDraw.Draw(avatar).ellipse(
                (0, 0, size - 1, size - 1), outline=(255, 255, 255, 210), width=1
            )
            return apply_opacity(avatar, CHANNEL_AVATAR_OPACITY)
        except Exception as e:
            _log(f"خطا در آماده‌سازی عکس کانال: {e}")

    avatar = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(avatar)
    draw.ellipse((1, 1, size - 2, size - 2), fill=(25, 25, 35, 235), outline=(255, 255, 255, 210), width=1)
    badge_font = font_badge or load_wm_font(max(11, size // 2))
    label = "R"
    bbox = draw.textbbox((0, 0), label, font=badge_font)
    lw = bbox[2] - bbox[0]
    lh = bbox[3] - bbox[1]
    draw.text(((size - lw) // 2, (size - lh) // 2 - 1), label, font=badge_font, fill=(255, 255, 255, 240))
    return apply_opacity(avatar, CHANNEL_AVATAR_OPACITY)


def build_bottom_shadow_overlay(width: int = WIDTH, height: int = HEIGHT) -> Image.Image:
    shadow_h = int(height * 0.52)
    start_y = height - shadow_h
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    max_alpha = 230
    for y in range(start_y, height):
        t = (y - start_y) / max(1, shadow_h - 1)
        t_soft = t ** 1.15
        smooth = t_soft * t_soft * t_soft * (t_soft * (t_soft * 6.0 - 15.0) + 10.0)
        alpha = int(max_alpha * smooth)
        draw.line([(0, y), (width - 1, y)], fill=(6, 6, 9, alpha))

    return overlay.filter(ImageFilter.GaussianBlur(radius=16))


def build_top_right_headphone_overlay(width: int = WIDTH, height: int = HEIGHT) -> Image.Image:
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    cx = width - 54
    cy = 56
    r = 16
    icon_col = (240, 240, 245, 200)

    draw.arc((cx - r, cy - r, cx + r, cy + r), start=180, end=360, fill=icon_col, width=3)
    draw.rounded_rectangle((cx - r - 3, cy - 1, cx - r + 4, cy + 12), radius=3, fill=icon_col)
    draw.rounded_rectangle((cx + r - 4, cy - 1, cx + r + 3, cy + 12), radius=3, fill=icon_col)

    line_top = cy + 26
    line_len = 135
    x1 = cx - 4
    x2 = cx + 7
    for dy in range(line_len):
        t = dy / max(1, line_len - 1)
        alpha1 = int(155 * ((1.0 - t) ** 1.3))
        alpha2 = int(115 * ((1.0 - t) ** 1.5))
        draw.point((x1, line_top + dy), fill=(240, 240, 245, alpha1))
        if dy < int(line_len * 0.85):
            draw.point((x2, line_top + dy), fill=(240, 240, 245, alpha2))

    return overlay


def parse_time_to_seconds(t_str: str) -> float:
    cleaned = t_str.strip()
    parts = [float(x.strip()) for x in cleaned.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600.0 + parts[1] * 60.0 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60.0 + parts[1]
    if len(parts) == 1:
        return parts[0]
    raise ValueError("فرمت زمان نامعتبر است. مثال درست: 00:35")


def format_seconds_mmss(sec: float) -> str:
    total = max(0, int(round(sec)))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _get_audio_duration(audio_path: str) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        audio_path,
    ]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.PIPE, timeout=15)
        val = float(out.decode("utf-8", errors="ignore").strip())
        if val > 0:
            return val
    except Exception:
        pass
    return float(MAX_DURATION)


def cut_audio_segment(
    audio_path: str, output_audio_path: str, start_str: str, end_str: str
) -> tuple[bool, float, str]:
    if not audio_path or not os.path.exists(audio_path):
        return False, 0.0, "فایل موزیک یافت نشد."

    start_sec = parse_time_to_seconds(start_str)
    end_sec = parse_time_to_seconds(end_str)
    if start_sec < 0 or end_sec <= start_sec:
        return False, 0.0, "زمان پایان باید بزرگ‌تر از زمان شروع باشد."

    duration = min(end_sec - start_sec, float(MAX_DURATION))

    cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        "1",
        "-ss",
        str(start_sec),
        "-i",
        audio_path,
        "-t",
        str(duration),
        "-vn",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        output_audio_path,
    ]
    try:
        subprocess.run(
            cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60
        )
        if not os.path.exists(output_audio_path) or os.path.getsize(output_audio_path) == 0:
            return False, 0.0, "برش موزیک خروجی تولید نکرد."
        return True, duration, f"برش {duration:.1f} ثانیه‌ای موزیک آماده شد."
    except subprocess.TimeoutExpired:
        return False, 0.0, "زمان برش موزیک بیش از حد طولانی شد."
    except subprocess.CalledProcessError as e:
        err_txt = (e.stderr or b"").decode("utf-8", errors="ignore").strip()
        return False, 0.0, f"خطا در برش موزیک:\n{err_txt[-800:]}"


def _extract_raw_rms(
    audio_path: str,
    total_frames: int,
    af_filter: str | None = None,
    sample_rate: int = 8000,
) -> list[float]:
    with tempfile.NamedTemporaryFile(suffix=".pcm", delete=False) as tf:
        pcm_path = tf.name

    cmd = ["ffmpeg", "-y", "-threads", "1", "-i", audio_path]
    if af_filter:
        cmd.extend(["-af", af_filter])
    cmd.extend(["-vn", "-f", "s16le", "-ac", "1", "-ar", str(sample_rate), pcm_path])

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=45)
        with open(pcm_path, "rb") as f:
            raw = f.read()
    except Exception as e:
        _log(f"خطا در استخراج PCM: {e}")
        return [0.0] * total_frames
    finally:
        if os.path.exists(pcm_path):
            try:
                os.remove(pcm_path)
            except Exception:
                pass

    if not raw:
        return [0.0] * total_frames

    count = len(raw) // 2
    samples = struct.unpack(f"<{count}h", raw[: count * 2])
    samples_per_frame = max(1, count // total_frames)

    out: list[float] = []
    for i in range(total_frames):
        chunk = samples[i * samples_per_frame : (i + 1) * samples_per_frame]
        if not chunk:
            out.append(0.0)
            continue
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk)) / 32768.0
        out.append(rms)
    return out


def _normalize_dynamic_envelope(
    raw_vals: list[float],
    attack: float = 0.82,
    release: float = 0.26,
    gamma: float = 1.45,
) -> list[float]:
    if not raw_vals:
        return []
    sorted_v = sorted(raw_vals)
    n = len(sorted_v)
    floor = sorted_v[int(n * 0.08)]
    ceil = sorted_v[min(n - 1, int(n * 0.98))]
    span = max(ceil - floor, 1e-5)

    out: list[float] = []
    prev = 0.0
    for v in raw_vals:
        norm = max(0.0, min(1.0, (v - floor) / span))
        shaped = norm ** gamma
        if shaped > prev:
            cur = prev + attack * (shaped - prev)
        else:
            cur = prev + release * (shaped - prev)
        out.append(cur)
        prev = cur
    return out


def extract_rhythm_and_vocal_envelopes(
    audio_path: str, start_sec: float, duration: float, fps: int
) -> tuple[list[float], list[float]]:
    total_frames = max(1, int(duration * fps))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        trimmed_wav = tf.name

    try:
        trim_cmd = [
            "ffmpeg", "-y", "-threads", "1",
            "-ss", f"{start_sec:.3f}",
            "-i", audio_path,
            "-t", f"{duration:.3f}",
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le",
            trimmed_wav,
        ]
        subprocess.run(trim_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=45)
        rhythm_raw = _extract_raw_rms(trimmed_wav, total_frames, "highpass=f=45,lowpass=f=220")
        vocal_raw = _extract_raw_rms(trimmed_wav, total_frames, "highpass=f=300,lowpass=f=3000")
        rhythm_env = _normalize_dynamic_envelope(rhythm_raw, attack=0.88, release=0.28, gamma=1.40)
        vocal_env = _normalize_dynamic_envelope(vocal_raw, attack=0.82, release=0.26, gamma=1.55)
        return rhythm_env, vocal_env
    except Exception:
        return [0.2] * total_frames, [0.2] * total_frames
    finally:
        if os.path.exists(trimmed_wav):
            try:
                os.remove(trimmed_wav)
            except Exception:
                pass


def draw_symmetrical_dot_bar_equalizer(
    frame: Image.Image,
    f_idx: int,
    rhythm_amp: float,
    vocal_amp: float,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
) -> int:
    core_col, glow_col = palette

    eq_w = 560
    eq_h = 110
    pad = 16
    canvas_w = eq_w + pad * 2
    canvas_h = eq_h + pad * 2

    start_x = (WIDTH - canvas_w) // 2
    base_y = HEIGHT - 280
    center_y = pad + eq_h // 2

    glow_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    main_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw_glow = ImageDraw.Draw(glow_layer)
    draw_main = ImageDraw.Draw(main_layer)

    wing_len = 52
    for dx in range(wing_len):
        t = dx / max(1, wing_len - 1)
        alpha = int(140 * (t ** 1.4))
        lx = pad + dx
        draw_main.point((lx, center_y), fill=(core_col[0], core_col[1], core_col[2], alpha))
        rx = pad + eq_w - 1 - dx
        draw_main.point((rx, center_y), fill=(core_col[0], core_col[1], core_col[2], alpha))

    inner_start = pad + wing_len + 6
    inner_end = pad + eq_w - wing_len - 6
    inner_w = inner_end - inner_start
    bar_count = 57
    step_x = inner_w / max(1, bar_count - 1)
    max_half_h = (eq_h // 2) - 8

    for i in range(bar_count):
        u = (i / max(1, bar_count - 1)) * 2.0 - 1.0
        abs_u = abs(u)
        x = int(inner_start + i * step_x)

        center_peak = math.exp(-((abs_u / 0.17) ** 2))
        side_peak = 0.52 * math.exp(-(((abs_u - 0.44) / 0.12) ** 2))
        profile = center_peak + side_peak

        if abs_u > 0.66:
            dot_alpha = int(195 * max(0.25, 1.0 - (abs_u - 0.66) / 0.36))
            draw_main.ellipse(
                (x - 1, center_y - 1, x + 1, center_y + 1),
                fill=(core_col[0], core_col[1], core_col[2], dot_alpha),
            )
            continue

        if abs_u < 0.28:
            energy = rhythm_amp * 0.55 + vocal_amp * 0.45
        else:
            energy = rhythm_amp * 0.50 + vocal_amp * 0.50

        half_h = int(max_half_h * profile * (0.04 + energy * 1.15))
        half_h = max(2, min(max_half_h, half_h))

        bar_w = 3 if abs_u < 0.25 else 2
        y1 = center_y - half_h
        y2 = center_y + half_h

        glow_a = int(min(210, 45 + energy * 165) * min(1.0, profile + 0.2))
        draw_glow.line([(x, y1), (x, y2)], fill=(glow_col[0], glow_col[1], glow_col[2], glow_a), width=bar_w + 4)
        draw_main.line([(x, y1), (x, y2)], fill=(core_col[0], core_col[1], core_col[2], 245), width=bar_w)

    glow_small = glow_layer.resize((canvas_w // 4, canvas_h // 4), Image.Resampling.BILINEAR)
    glow_blurred = glow_small.resize((canvas_w, canvas_h), Image.Resampling.BILINEAR)
    frame.paste(glow_blurred, (start_x, base_y), glow_blurred)
    frame.paste(main_layer, (start_x, base_y), main_layer)

    return base_y + pad + eq_h


def make_framed_bottom_watermark(
    tg_logo: Image.Image,
    ig_logo: Image.Image,
    channel_avatar: Image.Image,
    font_wm,
    icon_size: int = 14,
) -> Image.Image:
    temp_img = Image.new("RGBA", (1, 1))
    temp_draw = ImageDraw.Draw(temp_img)

    def text_size(txt: str) -> tuple[int, int]:
        bbox = temp_draw.textbbox((0, 0), txt, font=font_wm)
        return max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])

    tg_w, tg_h = text_size(TG_TEXT)
    ig_w, ig_h = text_size(IG_TEXT)

    icon_text_gap = 6
    row_gap = 5
    avatar_gap = 10
    wing_gap = 16
    wing_len = 86

    text_col_w = max(icon_size + icon_text_gap + tg_w, icon_size + icon_text_gap + ig_w)
    row_h = max(icon_size, tg_h, ig_h)
    text_col_h = row_h * 2 + row_gap

    avatar_w, avatar_h = channel_avatar.size
    center_w = avatar_w + avatar_gap + text_col_w
    total_h = max(avatar_h, text_col_h) + 8
    total_w = wing_len + wing_gap + center_w + wing_gap + wing_len

    block = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(block)
    mid_y = total_h // 2

    for dx in range(wing_len):
        t = dx / max(1, wing_len - 1)
        a = int(125 * (t ** 1.3))
        draw.point((dx, mid_y), fill=(230, 230, 235, a))
        draw.point((total_w - 1 - dx, mid_y), fill=(230, 230, 235, a))

    av_x = wing_len + wing_gap
    av_y = (total_h - avatar_h) // 2
    block.paste(channel_avatar, (av_x, av_y), channel_avatar)

    col_x = av_x + avatar_w + avatar_gap
    col_y = (total_h - text_col_h) // 2

    tg_icon_y = col_y + (row_h - icon_size) // 2
    tg_text_y = col_y + (row_h - tg_h) // 2
    block.paste(tg_logo, (col_x, tg_icon_y), tg_logo)
    draw.text(
        (col_x + icon_size + icon_text_gap, tg_text_y),
        TG_TEXT,
        font=font_wm,
        fill=(245, 245, 250, WM_TEXT_ALPHA),
    )

    row2_y = col_y + row_h + row_gap
    ig_icon_y = row2_y + (row_h - icon_size) // 2
    ig_text_y = row2_y + (row_h - ig_h) // 2
    block.paste(ig_logo, (col_x, ig_icon_y), ig_logo)
    draw.text(
        (col_x + icon_size + icon_text_gap, ig_text_y),
        IG_TEXT,
        font=font_wm,
        fill=(245, 245, 250, WM_TEXT_ALPHA),
    )

    return block


def build_synced_reel(
    video_path: str,
    audio_path: str,
    output_path: str,
    start_str: str,
    end_str: str,
    lyrics_text: str = "",
) -> tuple[bool, str]:
    if not video_path or not os.path.exists(video_path):
        return False, "ابتدا ویدئوی خام بدون واترماک را با دستور .setbg ثبت کنید."
    if not audio_path or not os.path.exists(audio_path):
        return False, "فایل موزیک یافت نشد."

    start_sec = parse_time_to_seconds(start_str)
    end_sec = parse_time_to_seconds(end_str)
    if start_sec < 0 or end_sec <= start_sec:
        return False, "زمان پایان باید بزرگ‌تر از زمان شروع باشد."

    duration = min(end_sec - start_sec, float(MAX_DURATION))

    selected_palette = random.choice(RANDOM_EQ_PALETTES)
    rhythm_env, vocal_env = extract_rhythm_and_vocal_envelopes(audio_path, start_sec, duration, FPS)
    bottom_shadow = build_bottom_shadow_overlay(WIDTH, HEIGHT)
    headphone_overlay = build_top_right_headphone_overlay(WIDTH, HEIGHT)

    ensure_default_logos()
    icon_px = 14
    font_wm = load_wm_font(14)

    tg_logo = apply_opacity(Image.open(TG_LOGO_PATH).resize((icon_px, icon_px)), WM_ICON_OPACITY)
    ig_logo = apply_opacity(Image.open(IG_LOGO_PATH).resize((icon_px, icon_px)), WM_ICON_OPACITY)
    channel_avatar = build_channel_avatar(size=CHANNEL_AVATAR_SIZE, font_badge=load_wm_font(14))

    wm_block = make_framed_bottom_watermark(
        tg_logo=tg_logo,
        ig_logo=ig_logo,
        channel_avatar=channel_avatar,
        font_wm=font_wm,
        icon_size=icon_px,
    )
    wm_w, wm_h = wm_block.size

    fixed_wm_x = (WIDTH - wm_w) // 2
    fixed_wm_y = HEIGHT - wm_h - 86

    is_video = video_path.lower().endswith((".mp4", ".mov", ".mkv", ".webm"))
    vid_input = ["-stream_loop", "-1", "-i", video_path] if is_video else ["-loop", "1", "-i", video_path]

    dec_cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        "1",
        *vid_input,
        "-an",
        "-t",
        str(duration),
        "-vf",
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},fps={FPS},setsar=1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]

    enc_cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-ss",
        str(start_sec),
        "-i",
        audio_path,
        "-t",
        str(duration),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-threads",
        "1",
        "-x264-params",
        "threads=1:rc-lookahead=0:sync-lookahead=0:bframes=0:ref=1",
        "-crf",
        "19",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-pix_fmt",
        "yuv420p",
        "-shortest",
        output_path,
    ]

    dec_proc = subprocess.Popen(dec_cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    enc_proc = subprocess.Popen(
        enc_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )

    frame_bytes_len = WIDTH * HEIGHT * 3
    total_frames = max(1, int(duration * FPS))
    written_frames = 0

    try:
        for f_idx in range(total_frames):
            raw_frame = dec_proc.stdout.read(frame_bytes_len) if dec_proc.stdout else b""
            if not raw_frame or len(raw_frame) < frame_bytes_len:
                break

            if enc_proc.poll() is not None or not enc_proc.stdin or enc_proc.stdin.closed:
                break

            frame = Image.frombytes("RGB", (WIDTH, HEIGHT), raw_frame).convert("RGBA")
            frame = Image.alpha_composite(frame, bottom_shadow)
            frame = Image.alpha_composite(frame, headphone_overlay)

            r_amp = rhythm_env[f_idx] if f_idx < len(rhythm_env) else 0.12
            v_amp = vocal_env[f_idx] if f_idx < len(vocal_env) else 0.12

            draw_symmetrical_dot_bar_equalizer(frame, f_idx, r_amp, v_amp, selected_palette)
            frame.paste(wm_block, (fixed_wm_x, fixed_wm_y), wm_block)

            try:
                enc_proc.stdin.write(frame.convert("RGB").tobytes())
                written_frames += 1
            except (BrokenPipeError, ValueError, OSError):
                break

        if dec_proc.stdout:
            try:
                if not dec_proc.stdout.closed:
                    dec_proc.stdout.close()
            except Exception:
                pass
        if enc_proc.stdin:
            try:
                if not enc_proc.stdin.closed:
                    enc_proc.stdin.close()
            except Exception:
                pass
            enc_proc.stdin = None

        try:
            dec_proc.wait(timeout=30)
        except Exception:
            pass

        enc_err = ""
        if enc_proc.stderr:
            try:
                enc_err = enc_proc.stderr.read().decode("utf-8", errors="ignore").strip()
                enc_proc.stderr.close()
            except Exception:
                pass

        enc_proc.wait(timeout=90)

        rc = enc_proc.returncode
        file_ready = (
            written_frames > 0
            and os.path.exists(output_path)
            and os.path.getsize(output_path) > 0
        )

        if rc not in (0, None):
            if rc == -9:
                return False, "خطا در ffmpeg (کد -9): رم کانتینر در لحظه انکود پر شد."
            if not file_ready:
                return False, f"خطا در ffmpeg (کد {rc}):\n{enc_err[-800:]}"

        if not file_ready:
            return False, "فایل ویدئویی نهایی ساخته نشد."

        return True, f"ریلز {duration:.0f} ثانیه‌ای آماده شد."

    except Exception as e:
        for p in (dec_proc, enc_proc):
            if p.poll() is None:
                try:
                    p.kill()
                except Exception:
                    pass
        return False, f"خطا در ساخت ویدئو: {type(e).__name__}: {str(e)[:250]}"


# ============================================================
# بخش ۲: اکولایزر طیف فرکانسی واقعی ۲۸ بانده (FFT 512) - بالانس ریتم و وکال
# ============================================================


def _radix2_fft_magnitudes(samples: list[float]) -> list[float]:
    """محاسبه سریع FFT در پایتون خالص بدون نیاز به numpy."""
    n = len(samples)
    j = 0
    re_arr = list(samples)
    im_arr = [0.0] * n
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            re_arr[i], re_arr[j] = re_arr[j], re_arr[i]

    length = 2
    while length <= n:
        half = length >> 1
        ang = -2.0 * math.pi / length
        wlen_r = math.cos(ang)
        wlen_i = math.sin(ang)
        for i in range(0, n, length):
            wr, wi = 1.0, 0.0
            for k in range(half):
                u_r = re_arr[i + k]
                u_i = im_arr[i + k]
                v_r = re_arr[i + k + half] * wr - im_arr[i + k + half] * wi
                v_i = re_arr[i + k + half] * wi + im_arr[i + k + half] * wr
                re_arr[i + k] = u_r + v_r
                im_arr[i + k] = u_i + v_i
                re_arr[i + k + half] = u_r - v_r
                im_arr[i + k + half] = u_i - v_i
                wr, wi = wr * wlen_r - wi * wlen_i, wr * wlen_i + wi * wlen_r
        length <<= 1

    half_n = n // 2
    return [math.hypot(re_arr[i], im_arr[i]) for i in range(half_n)]


def _extract_multiband_spectrum(
    audio_path: str,
    total_frames: int,
    num_bands: int = 28,
    sample_rate: int = 16000,
) -> list[list[float]]:
    """
    استخراج طیف ۲۸ بانده با دقت بالا (FFT 512) و بالانس ریتم + وکال:
    - باندهای 0 تا 5: بیس و ضرب (60Hz تا 240Hz)
    - باندهای 6 تا 19: وکال و ملودی (250Hz تا 3400Hz) با وضوح بالا
    - باندهای 20 تا 27: زیرصداها و ریتم‌های ریز (3400Hz تا 7200Hz)
    """
    with tempfile.NamedTemporaryFile(suffix=".pcm", delete=False) as tf:
        pcm_path = tf.name

    cmd = [
        "ffmpeg", "-y", "-threads", "1",
        "-i", audio_path,
        "-vn", "-f", "s16le", "-ac", "1", "-ar", str(sample_rate),
        pcm_path,
    ]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=45)
        with open(pcm_path, "rb") as f:
            raw = f.read()
    except Exception as e:
        _log(f"خطا در استخراج طیف صوتی: {e}")
        return [[0.0] * num_bands for _ in range(total_frames)]
    finally:
        if os.path.exists(pcm_path):
            try:
                os.remove(pcm_path)
            except Exception:
                pass

    if not raw:
        return [[0.0] * num_bands for _ in range(total_frames)]

    count = len(raw) // 2
    samples = struct.unpack(f"<{count}h", raw[: count * 2])
    fft_size = 512
    hann = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (fft_size - 1))) for i in range(fft_size)]

    min_bin = 2
    max_bin = 230
    band_ranges: list[tuple[int, int]] = []
    for b in range(num_bands):
        t0 = b / num_bands
        t1 = (b + 1) / num_bands
        b0 = int(round(min_bin * ((max_bin / min_bin) ** t0)))
        b1 = int(round(min_bin * ((max_bin / min_bin) ** t1)))
        if b1 <= b0:
            b1 = b0 + 1
        band_ranges.append((min(b0, max_bin), min(b1, max_bin + 1)))

    raw_frames: list[list[float]] = []
    samples_per_frame = max(1, count // total_frames)

    for f_idx in range(total_frames):
        center_pos = f_idx * samples_per_frame
        start_pos = max(0, min(count - fft_size, center_pos))
        if count < fft_size:
            chunk = [s / 32768.0 for s in samples] + [0.0] * (fft_size - count)
        else:
            chunk = [samples[start_pos + k] / 32768.0 for k in range(fft_size)]

        windowed = [chunk[k] * hann[k] for k in range(fft_size)]
        mags = _radix2_fft_magnitudes(windowed)

        frame_bands: list[float] = []
        for b_idx, (b0, b1) in enumerate(band_ranges):
            seg = mags[b0:b1]
            if b_idx < 6:
                weight = 0.85
            elif b_idx < 20:
                weight = 1.45
            else:
                weight = 1.85
            val = (sum(seg) / max(1, len(seg))) * weight
            frame_bands.append(val)
        raw_frames.append(frame_bands)

    band_floors = [0.0] * num_bands
    band_ceils = [1.0] * num_bands
    for b in range(num_bands):
        col = sorted(raw_frames[f][b] for f in range(total_frames))
        band_floors[b] = col[int(len(col) * 0.10)]
        band_ceils[b] = max(col[min(len(col) - 1, int(len(col) * 0.97))], band_floors[b] + 1e-4)

    smoothed: list[list[float]] = []
    prev_bands = [0.0] * num_bands
    for f in range(total_frames):
        cur_bands: list[float] = []
        for b in range(num_bands):
            norm = (raw_frames[f][b] - band_floors[b]) / (band_ceils[b] - band_floors[b])
            norm = max(0.0, min(1.0, norm)) ** 1.18

            attack = 0.68 if b < 6 else 0.76
            release = 0.28 if b < 6 else 0.34
            if norm > prev_bands[b]:
                val = prev_bands[b] + attack * (norm - prev_bands[b])
            else:
                val = prev_bands[b] + release * (norm - prev_bands[b])
            cur_bands.append(val)

        # ترکیب متعادل مرکز: بیس + حضور وکال تا وسط در زمان خواندن خالی نشود
        vocal_core = sum(cur_bands[7:17]) / 10.0
        for b in range(6):
            cur_bands[b] = cur_bands[b] * 0.58 + vocal_core * 0.42

        # هموارسازی بسیار سبک بین میله‌های مجاور تا انعطاف و استقلال میله‌ها حفظ شود
        blended: list[float] = []
        for b in range(num_bands):
            left = cur_bands[b - 1] if b > 0 else cur_bands[b]
            right = cur_bands[b + 1] if b < num_bands - 1 else cur_bands[b]
            blended.append(cur_bands[b] * 0.80 + (left + right) * 0.10)

        smoothed.append(blended)
        prev_bands = cur_bands

    return smoothed


def render_hd_black_equalizer_frame(
    f_idx: int,
    bands: list[float],
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
    width: int = EQ_ONLY_WIDTH,
    height: int = EQ_ONLY_HEIGHT,
) -> Image.Image:
    """رندر اکولایزر انعطاف‌پذیر و متقارن با بالانس ریتم و وکال."""
    core_col, glow_col = palette

    bg = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    main_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    draw_glow = ImageDraw.Draw(glow_layer)
    draw_main = ImageDraw.Draw(main_layer)

    center_y = height // 2
    pad_x = 30
    wing_len = 56

    for dx in range(wing_len):
        t = dx / max(1, wing_len - 1)
        alpha = int(135 * (t ** 1.45))
        col = (core_col[0], core_col[1], core_col[2], alpha)
        lx = pad_x + dx
        rx = width - 1 - pad_x - dx
        draw_main.line([(lx, center_y), (lx, center_y + 1)], fill=col)
        draw_main.line([(rx, center_y), (rx, center_y + 1)], fill=col)

    inner_start = pad_x + wing_len + 10
    inner_end = width - pad_x - wing_len - 10
    inner_w = inner_end - inner_start
    bar_count = 61
    step_x = inner_w / max(1, bar_count - 1)
    max_half_h = int(height * 0.43)
    num_bands = max(1, len(bands))

    for i in range(bar_count):
        u = (i / max(1, bar_count - 1)) * 2.0 - 1.0
        abs_u = abs(u)
        x = int(round(inner_start + i * step_x))

        if abs_u > 0.74:
            fade = max(0.20, 1.0 - (abs_u - 0.74) / 0.28)
            dot_alpha = int(205 * fade)
            draw_main.ellipse(
                (x - 1, center_y - 1, x + 1, center_y + 1),
                fill=(core_col[0], core_col[1], core_col[2], dot_alpha),
            )
            continue

        norm_pos = abs_u / 0.74
        band_pos = norm_pos * (num_bands - 1)
        b_lo = int(band_pos)
        b_hi = min(num_bands - 1, b_lo + 1)
        frac = band_pos - b_lo
        energy = bands[b_lo] * (1.0 - frac) + bands[b_hi] * frac

        edge_taper = math.cos(norm_pos * (math.pi / 2.0)) ** 0.45

        half_h = int(max_half_h * edge_taper * (0.04 + energy * 1.05))
        half_h = max(2, min(max_half_h, half_h))

        half_w = 2 if abs_u < 0.16 else 1
        radius = half_w
        y1 = center_y - half_h
        y2 = center_y + half_h

        glow_a = int(min(210, 35 + energy * 175) * max(0.28, edge_taper))
        draw_glow.rounded_rectangle(
            (x - half_w - 2, y1 - 2, x + half_w + 2, y2 + 2),
            radius=radius + 2,
            fill=(glow_col[0], glow_col[1], glow_col[2], glow_a),
        )
        draw_main.rounded_rectangle(
            (x - half_w, y1, x + half_w, y2),
            radius=radius,
            fill=(core_col[0], core_col[1], core_col[2], 252),
        )

    glow_small = glow_layer.resize((width // 4, height // 4), Image.Resampling.BILINEAR)
    glow_blurred = glow_small.resize((width, height), Image.Resampling.BILINEAR)
    out = Image.alpha_composite(bg, glow_blurred)
    out = Image.alpha_composite(out, main_layer)
    return out.convert("RGB")


def build_black_eq_video(
    audio_path: str,
    output_path: str,
    start_str: str | None = None,
    end_str: str | None = None,
    use_random_palette: bool = False,
) -> tuple[bool, str]:
    if not audio_path or not os.path.exists(audio_path):
        return False, "فایل موزیک یافت نشد."

    if start_str and end_str:
        start_sec = parse_time_to_seconds(start_str)
        end_sec = parse_time_to_seconds(end_str)
        if start_sec < 0 or end_sec <= start_sec:
            return False, "زمان پایان باید بزرگ‌تر از زمان شروع باشد."
        duration = min(end_sec - start_sec, float(MAX_DURATION))
    elif start_str:
        start_sec = parse_time_to_seconds(start_str)
        if start_sec < 0:
            return False, "زمان شروع نامعتبر است."
        total_dur = _get_audio_duration(audio_path)
        duration = min(max(1.0, total_dur - start_sec), float(MAX_DURATION))
    else:
        start_sec = 0.0
        duration = min(_get_audio_duration(audio_path), float(MAX_DURATION))

    selected_palette = (
        random.choice(RANDOM_EQ_PALETTES)
        if use_random_palette
        else ((255, 255, 255), (255, 232, 224))
    )

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        trimmed_wav = tf.name

    enc_proc = None
    try:
        trim_cmd = [
            "ffmpeg",
            "-y",
            "-threads", "1",
            "-ss", f"{start_sec:.3f}",
            "-i", audio_path,
            "-t", f"{duration:.3f}",
            "-vn",
            "-ac", "2",
            "-ar", "44100",
            "-c:a", "pcm_s16le",
            trimmed_wav,
        ]
        trim_res = subprocess.run(
            trim_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60
        )
        if trim_res.returncode != 0 or not os.path.exists(trimmed_wav) or os.path.getsize(trimmed_wav) < 1000:
            t_err = (trim_res.stderr or b"").decode("utf-8", errors="ignore").strip()
            return False, f"خطا در برش صدا:\n{t_err[-400:]}"

        total_frames = max(1, int(duration * EQ_ONLY_FPS))

        spectrum_frames = _extract_multiband_spectrum(
            trimmed_wav, total_frames=total_frames, num_bands=28, sample_rate=16000
        )

        enc_cmd = [
            "ffmpeg",
            "-y",
            "-threads", "1",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{EQ_ONLY_WIDTH}x{EQ_ONLY_HEIGHT}",
            "-pix_fmt", "rgb24",
            "-r", str(EQ_ONLY_FPS),
            "-i", "-",
            "-i", trimmed_wav,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-threads", "1",
            "-x264-params", "threads=1:rc-lookahead=0:sync-lookahead=0:bframes=0:ref=1",
            "-crf", "17",
            "-c:a", "aac",
            "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-shortest",
            output_path,
        ]

        enc_proc = subprocess.Popen(
            enc_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )

        for f_idx in range(total_frames):
            if enc_proc.poll() is not None:
                break
            if not enc_proc.stdin or enc_proc.stdin.closed:
                break

            frame_rgb = render_hd_black_equalizer_frame(
                f_idx=f_idx,
                bands=spectrum_frames[f_idx],
                palette=selected_palette,
                width=EQ_ONLY_WIDTH,
                height=EQ_ONLY_HEIGHT,
            )
            try:
                enc_proc.stdin.write(frame_rgb.tobytes())
            except (BrokenPipeError, ValueError, OSError):
                break

        if enc_proc.stdin:
            try:
                if not enc_proc.stdin.closed:
                    enc_proc.stdin.close()
            except Exception:
                pass
            enc_proc.stdin = None

        enc_err = ""
        if enc_proc.stderr:
            try:
                enc_err = enc_proc.stderr.read().decode("utf-8", errors="ignore").strip()
                enc_proc.stderr.close()
            except Exception:
                pass

        enc_proc.wait(timeout=90)

        if enc_proc.returncode not in (0, None):
            if enc_proc.returncode == -9:
                return False, "خطا در ffmpeg (کد -9): رم سرور در لحظه رندر پر شد."
            return False, f"خطا در ffmpeg (کد {enc_proc.returncode}):\n{enc_err[-500:]}"

        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            return False, f"فایل خروجی ساخته نشد:\n{enc_err[-400:]}"

        return True, f"اکولایزر طیف واقعی ۲۸ بانده ({duration:.0f} ثانیه | {EQ_ONLY_FPS}fps) آماده شد."

    except Exception as e:
        return False, f"خطا در ساخت اکولایزر: {type(e).__name__}: {str(e)[:250]}"
    finally:
        if enc_proc is not None and enc_proc.poll() is None:
            try:
                enc_proc.kill()
                enc_proc.wait(timeout=5)
            except Exception:
                pass
        if os.path.exists(trimmed_wav):
            try:
                os.remove(trimmed_wav)
            except Exception:
                pass


# ============================================================
# بخش ۳: ادیت متادیتا، کاور و ساخت دموی ویس سالم برای کانال
# ============================================================


def _clean_music_label(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    cleaned = re.sub(r"\.(mp3|m4a|wav|ogg|flac|aac)$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"https?://\S+|t\.me/\S+|www\.\S+|@\w+", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"[\[\(][^\]\)]*(?:\.ir|\.com|\.net|music|remix|320|128|channel|tg)[^\]\)]*[\]\)]",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = cleaned.replace("_", " ").replace("|", " ")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -–—•·")
    return cleaned


def _probe_audio_info(audio_path: str) -> tuple[float, str, str]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:format_tags=title,artist",
        "-of",
        "json",
        audio_path,
    ]
    duration = 0.0
    title = ""
    artist = ""
    try:
        raw = subprocess.check_output(cmd, stderr=subprocess.PIPE, timeout=15)
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        fmt = data.get("format", {})
        duration = float(fmt.get("duration") or 0.0)
        tags = fmt.get("tags") or {}
        lower_tags = {str(k).lower(): str(v) for k, v in tags.items()}
        title = lower_tags.get("title", "")
        artist = lower_tags.get("artist", "")
    except Exception:
        pass
    return duration, title, artist


def _get_active_cover_path() -> str | None:
    if os.path.exists(COVER_FALLBACK_PATH) and os.path.getsize(COVER_FALLBACK_PATH) > 0:
        return COVER_FALLBACK_PATH
    if os.path.exists(CHANNEL_LOGO_PATH) and os.path.getsize(CHANNEL_LOGO_PATH) > 0:
        return CHANNEL_LOGO_PATH
    return None


def _prepare_cover_images(cover_path: str | None, workdir: str) -> tuple[str | None, str | None]:
    if not cover_path or not os.path.exists(cover_path):
        return None, None
    try:
        img = Image.open(cover_path).convert("RGB")
        w, h = img.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        square = img.crop((left, top, left + side, top + side))

        embed_path = os.path.join(workdir, "cover_embed.jpg")
        thumb_path = os.path.join(workdir, "cover_thumb.jpg")

        embed_size = min(800, side)
        square.resize((embed_size, embed_size), Image.Resampling.LANCZOS).save(
            embed_path, format="JPEG", quality=92
        )
        square.resize((320, 320), Image.Resampling.LANCZOS).save(
            thumb_path, format="JPEG", quality=88
        )
        return embed_path, thumb_path
    except Exception as e:
        _log(f"خطا در آماده‌سازی کاور موزیک: {e}")
        return None, None


def prepare_channel_music_package(
    audio_path: str,
    workdir: str,
    demo_start_str: str | None = None,
    demo_end_str: str | None = None,
    custom_title: str | None = None,
    custom_artist: str | None = None,
    fallback_title: str = "",
    fallback_artist: str = "",
) -> tuple[bool, dict | str]:
    """
    آماده‌سازی پکیج کامل موزیک برای انتشار فوری در کانال:
    1. فایل کامل MP3 با متادیتای تمیز (Title - @remixiyu) و کاور اختصاصی
    2. دموی ویس سالم (Opus 48k Mono) با تایم دستی و Fade In / Out بدون قطع‌شدگی
    """
    if not audio_path or not os.path.exists(audio_path):
        return False, "فایل موزیک یافت نشد."

    total_dur, probe_title, probe_artist = _probe_audio_info(audio_path)
    if total_dur <= 0:
        total_dur = _get_audio_duration(audio_path)

    clean_title = (
        custom_title.strip()
        if custom_title and custom_title.strip()
        else _clean_music_label(probe_title) or _clean_music_label(fallback_title) or "Remix"
    )
    clean_artist = (
        custom_artist.strip()
        if custom_artist and custom_artist.strip()
        else _clean_music_label(probe_artist) or _clean_music_label(fallback_artist) or CHANNEL_USERNAME
    )

    tagged_title = f"{clean_title} - {CHANNEL_USERNAME}"
    safe_filename = re.sub(r"[^\w\s\-\.\u0600-\u06FF]", "", clean_title).strip() or "Remix"
    safe_filename = re.sub(r"\s+", "_", safe_filename)[:45]
    full_mp3_path = os.path.join(workdir, f"{safe_filename}_{CHANNEL_USERNAME}.mp3")
    demo_ogg_path = os.path.join(workdir, "demo_voice.ogg")

    cover_path = _get_active_cover_path()
    embed_cover_jpg, ready_thumb = _prepare_cover_images(cover_path, workdir)

    full_cmd = ["ffmpeg", "-y", "-threads", "1", "-i", audio_path]
    if embed_cover_jpg:
        full_cmd.extend(["-i", embed_cover_jpg])

    full_cmd.extend(["-map_metadata", "-1", "-map", "0:a:0"])
    if embed_cover_jpg:
        full_cmd.extend([
            "-map", "1:v:0",
            "-c:v", "copy",
            "-disposition:v:0", "attached_pic",
            "-metadata:s:v", "title=Album cover",
            "-metadata:s:v", "comment=Cover (front)",
        ])
    else:
        full_cmd.append("-vn")

    full_cmd.extend([
        "-c:a", "libmp3lame",
        "-b:a", "320k",
        "-id3v2_version", "3",
        "-metadata", f"title={tagged_title}",
        "-metadata", f"artist={clean_artist}",
        "-metadata", f"album={CHANNEL_USERNAME}",
        "-metadata", f"comment={CHANNEL_LINK}",
        full_mp3_path,
    ])

    try:
        subprocess.run(full_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=90)
    except subprocess.TimeoutExpired:
        return False, "زمان پردازش فایل کامل موزیک بیش از حد طولانی شد."
    except subprocess.CalledProcessError as e:
        err = (e.stderr or b"").decode("utf-8", errors="ignore").strip()
        return False, f"خطا در ادیت فایل کامل موزیک:\n{err[-600:]}"

    if demo_start_str:
        demo_start = max(0.0, parse_time_to_seconds(demo_start_str))
        if demo_start >= total_dur - 2.0:
            return False, f"زمان شروع دمو ({demo_start_str}) از کل مدت آهنگ بیشتر است."
    else:
        if total_dur > DEMO_DURATION + 35.0:
            demo_start = 35.0
        elif total_dur > DEMO_DURATION + 10.0:
            demo_start = max(0.0, (total_dur - DEMO_DURATION) * 0.35)
        else:
            demo_start = 0.0

    if demo_end_str:
        demo_end = parse_time_to_seconds(demo_end_str)
        if demo_end <= demo_start:
            return False, "زمان پایان دمو باید بزرگ‌تر از زمان شروع دمو باشد."
        demo_dur = min(demo_end - demo_start, total_dur - demo_start, float(MAX_DURATION))
    else:
        demo_dur = min(DEMO_DURATION, max(2.0, total_dur - demo_start))

    fade_in = min(1.8, demo_dur * 0.15)
    fade_out = min(2.5, demo_dur * 0.20)
    fade_out_start = max(0.0, demo_dur - fade_out)

    af_chain = (
        f"asetpts=PTS-STARTPTS,"
        f"afade=t=in:st=0:d={fade_in:.2f},"
        f"afade=t=out:st={fade_out_start:.2f}:d={fade_out:.2f}"
    )

    demo_cmd = [
        "ffmpeg",
        "-y",
        "-threads", "1",
        "-ss", f"{demo_start:.2f}",
        "-i", audio_path,
        "-t", f"{demo_dur:.2f}",
        "-vn",
        "-af", af_chain,
        "-c:a", "libopus",
        "-b:a", "48k",
        "-ar", "48000",
        "-ac", "1",
        "-f", "ogg",
        demo_ogg_path,
    ]

    try:
        subprocess.run(demo_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60)
    except subprocess.TimeoutExpired:
        return False, "زمان ساخت دموی ویس بیش از حد طولانی شد."
    except subprocess.CalledProcessError as e:
        err = (e.stderr or b"").decode("utf-8", errors="ignore").strip()
        return False, f"خطا در ساخت دموی ویس:\n{err[-600:]}"

    return True, {
        "full_path": full_mp3_path,
        "demo_path": demo_ogg_path,
        "thumb_path": ready_thumb,
        "title": clean_title,
        "tagged_title": tagged_title,
        "artist": clean_artist,
        "duration": int(round(total_dur)),
        "demo_duration": int(round(demo_dur)),
        "demo_start": int(round(demo_start)),
        "demo_start_mmss": format_seconds_mmss(demo_start),
    }
