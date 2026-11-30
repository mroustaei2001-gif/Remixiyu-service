import math
import os
import random
import struct
import subprocess
import sys
import tempfile
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TG_TEXT = "t.me/remixiyu"
IG_TEXT = "remixiyu"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TG_LOGO_PATH = os.path.join(BASE_DIR, "tg_logo.png")
IG_LOGO_PATH = os.path.join(BASE_DIR, "ig_logo.png")
CHANNEL_LOGO_PATH = os.path.join(BASE_DIR, "channel_logo.png")
COVER_FALLBACK_PATH = os.path.join(BASE_DIR, "cover.png")

MAX_DURATION = 60
WIDTH = 720
HEIGHT = 1280
FPS = 20

# تنظیمات خروجی اکولایزر خالی با پس‌زمینه مشکی مطلق (برای کپ‌کات)
EQ_ONLY_WIDTH = 1080
EQ_ONLY_HEIGHT = 280
EQ_ONLY_FPS = 30

# تنظیمات ظاهری قالب
WM_TEXT_ALPHA = 180
WM_ICON_OPACITY = 0.94
CHANNEL_AVATAR_SIZE = 34
CHANNEL_AVATAR_OPACITY = 0.96

# پالت‌های رندومِ ملایم و شیک برای اکولایزر (رنگ اصلی میله‌ها، رنگ هاله نوری)
RANDOM_EQ_PALETTES = [
    ((255, 248, 238), (255, 195, 130)),  # سفید گرم + هاله طلایی/کهربایی (مشابه طرح مرجع)
    ((242, 252, 255), (110, 220, 255)),  # سفید یخی + هاله آبی آسمانی
    ((255, 242, 248), (240, 145, 190)),  # سفید صدفی + هاله صورتی ملایم
    ((245, 242, 255), (175, 140, 255)),  # سفید مهتابی + هاله یاسی نرم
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
    """شفافیت تصویر RGBA را بر اساس ضریب alpha_factor تنظیم می‌کند."""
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
    """عکس کانال را به‌صورت دایره‌ای و جمع‌وجور کنار واترمارک آماده می‌کند."""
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
    """
    هاله سایه کاملاً یکنواخت و بدون خط مرز در پایین صفحه:
    با منحنی Smootherstep و بلور عمودی تا انتقال از تصویر به سایه اصلاً به چشم نیاید.
    """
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
    """
    آیکون مینیمال هدفون در گوشه بالا-راست همراه با دو خط عمودیِ محوشونده
    (الهام‌گرفته از طرح مرجع).
    """
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    cx = width - 54
    cy = 56
    r = 16
    icon_col = (240, 240, 245, 200)

    # کمان بالایی هدفون
    draw.arc((cx - r, cy - r, cx + r, cy + r), start=180, end=360, fill=icon_col, width=3)
    # گوشی چپ و راست هدفون
    draw.rounded_rectangle((cx - r - 3, cy - 1, cx - r + 4, cy + 12), radius=3, fill=icon_col)
    draw.rounded_rectangle((cx + r - 4, cy - 1, cx + r + 3, cy + 12), radius=3, fill=icon_col)

    # دو خط عمودیِ ظریف و محوشونده زیر هدفون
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
    if len(parts) == 2:
        return parts[0] * 60.0 + parts[1]
    elif len(parts) == 1:
        return parts[0]
    raise ValueError("فرمت زمان نامعتبر است. مثال درست: 00:35")


def _get_audio_duration(audio_path: str) -> float:
    """مدت زمان دقیق فایل صوتی را با ffprobe می‌خواند."""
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
    """برش دقیق موزیک بین زمان شروع و پایان (حداکثر ۶۰ ثانیه)."""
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
        "-t",
        str(duration),
        "-i",
        audio_path,
        "-vn",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        output_audio_path,
    ]
    try:
        subprocess.run(
            cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60
        )
        if not os.path.exists(output_audio_path) or os.path.getsize(output_audio_path) == 0:
            return False, 0.0, "برش موزیک خروجی تولید نکرد."
        return True, duration, f"برش {duration:.1f} ثانیه‌ای موزیک آماده شد."
    except subprocess.TimeoutExpired:
        return False, 0.0, "زمان برش موزیک بیش از حد طولانی شد."
    except subprocess.CalledProcessError as e:
        err_txt = (e.stderr or b"").decode("utf-8", errors="ignore").strip()
        return False, 0.0, f"خطا در برش موزیک:\n{err_txt[-800:]}"


def _extract_pcm_envelope(
    audio_path: str,
    start_sec: float,
    duration: float,
    total_frames: int,
    af_filter: str | None = None,
    gain: float = 5.0,
    sample_rate: int = 8000,
) -> list[float]:
    """انرژی هر فریم از سیگنال صوتی را برای باند فرکانسی مشخص استخراج می‌کند."""
    with tempfile.NamedTemporaryFile(suffix=".pcm", delete=False) as tf:
        pcm_path = tf.name

    cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        "1",
        "-ss",
        str(start_sec),
        "-t",
        str(duration),
        "-i",
        audio_path,
    ]
    if af_filter:
        cmd.extend(["-af", af_filter])
    cmd.extend(
        [
            "-f",
            "s16le",
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            pcm_path,
        ]
    )

    try:
        subprocess.run(
            cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45
        )
        with open(pcm_path, "rb") as f:
            raw = f.read()
    except Exception:
        return [0.22] * total_frames
    finally:
        if os.path.exists(pcm_path):
            os.remove(pcm_path)

    if not raw:
        return [0.22] * total_frames

    count = len(raw) // 2
    samples = struct.unpack(f"<{count}h", raw[: count * 2])
    samples_per_frame = max(1, count // total_frames)

    out: list[float] = []
    for i in range(total_frames):
        chunk = samples[i * samples_per_frame : (i + 1) * samples_per_frame]
        if not chunk:
            out.append(0.04)
            continue
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk)) / 32768.0
        val = min(1.0, (rms * gain) ** 0.78)
        out.append(max(0.03, val))
    return out


def extract_rhythm_and_vocal_envelopes(
    audio_path: str, start_sec: float, duration: float, fps: int
) -> tuple[list[float], list[float]]:
    """
    تشخیص مجزای ریتم و وکال با حساسیت بالا روی وکال (صدای خواننده و کلمات تاکیدی):
    - باند وکال دقیقاً روی محدوده صدای انسان (320Hz تا 3400Hz) با گین بالا و واکنش سریع.
    """
    total_frames = max(1, int(duration * fps))

    rhythm_raw = _extract_pcm_envelope(
        audio_path,
        start_sec,
        duration,
        total_frames,
        af_filter="lowpass=f=220:p=1,highpass=f=45:p=1",
        gain=5.0,
        sample_rate=8000,
    )

    vocal_raw = _extract_pcm_envelope(
        audio_path,
        start_sec,
        duration,
        total_frames,
        af_filter="highpass=f=320:p=2,lowpass=f=3400:p=2",
        gain=7.8,
        sample_rate=8000,
    )

    rhythm_avg = sum(rhythm_raw) / max(1, len(rhythm_raw))
    vocal_avg = sum(vocal_raw) / max(1, len(vocal_raw))

    rhythm_env: list[float] = []
    vocal_env: list[float] = []

    prev_r_raw = rhythm_raw[0] if rhythm_raw else 0.2
    prev_v_raw = vocal_raw[0] if vocal_raw else 0.2
    prev_r_out = 0.18
    prev_v_out = 0.15

    for r_cur, v_cur in zip(rhythm_raw, vocal_raw):
        r_hit = max(0.0, r_cur - prev_r_raw) * 1.8
        if r_cur > rhythm_avg * 1.2:
            r_hit += (r_cur - rhythm_avg * 1.2) * 0.7
        r_target = min(1.0, r_cur * 0.85 + r_hit)
        r_out = max(0.05, r_target * 0.80 + prev_r_out * 0.20)

        v_onset = max(0.0, v_cur - prev_v_raw) * 2.6
        v_boost = 0.0
        if v_cur > vocal_avg * 1.05:
            v_boost = (v_cur - vocal_avg * 1.05) * 1.25
        v_target = min(1.0, v_cur * 0.95 + v_onset + v_boost)

        if v_target > prev_v_out:
            v_out = v_target * 0.92 + prev_v_out * 0.08
        else:
            v_out = v_target * 0.72 + prev_v_out * 0.28
        v_out = max(0.04, min(1.0, v_out))

        rhythm_env.append(r_out)
        vocal_env.append(v_out)

        prev_r_raw, prev_v_raw = r_cur, v_cur
        prev_r_out, prev_v_out = r_out, v_out

    return rhythm_env, vocal_env


def draw_symmetrical_dot_bar_equalizer(
    frame: Image.Image,
    f_idx: int,
    rhythm_amp: float,
    vocal_amp: float,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
) -> int:
    """
    اکولایزر متقارنِ خطی-نقطه‌ای (مشابه طرح مرجع) با حساسیت بالا روی وکال:
    - در مرکز: میله‌های عمودیِ درخشانِ متقارن با ۳ قله (قله اصلی در وسط، دو قله کوچک‌تر در طرفین)
    - در دو طرف: تبدیل نرم میله‌ها به نقطه‌های ریز و خط‌های افقیِ محوشونده
    """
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
    phase = f_idx * 0.24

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

        vocal_weight = 0.84 if abs_u < 0.30 else 0.65
        rhythm_weight = 1.0 - vocal_weight
        energy = vocal_amp * vocal_weight + rhythm_amp * rhythm_weight

        ripple = 0.72 + 0.28 * abs(math.sin(phase - abs_u * 8.5))
        half_h = int(max_half_h * profile * (0.14 + energy * 1.05) * ripple)
        half_h = max(2, min(max_half_h, half_h))

        bar_w = 3 if abs_u < 0.25 else 2
        y1 = center_y - half_h
        y2 = center_y + half_h

        glow_a = int(min(210, 90 + energy * 120) * min(1.0, profile + 0.2))
        draw_glow.line([(x, y1), (x, y2)], fill=(glow_col[0], glow_col[1], glow_col[2], glow_a), width=bar_w + 4)
        draw_main.line([(x, y1), (x, y2)], fill=(core_col[0], core_col[1], core_col[2], 245), width=bar_w)

    glow_blurred = glow_layer.filter(ImageFilter.GaussianBlur(radius=6))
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
    """
    عکس کانال + آیدی‌های تلگرام و اینستاگرام را به‌صورت شیک و جمع‌وجور می‌سازد
    و در دو طرف آن دو خط افقیِ ظریفِ محوشونده (مشابه طرح مرجع) قرار می‌دهد.
    """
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
    """
    کلیپ پس‌زمینه را هم‌اندازه تایم موزیک کات می‌زند، صدای اصلی کلیپ را قطع می‌کند،
    قالب الهام‌گرفته از طرح هدفون + اکولایزر متقارنِ خطی-نقطه‌ایِ حساس به وکال +
    سایه محو پایین + واترمارک بین دو خط افقی را اعمال می‌کند.
    """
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
    _log(f"شروع ساخت ریلز {duration:.1f} ثانیه‌ای با اکولایزر حساس به وکال و پالت: {selected_palette}")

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
        "-t",
        str(duration),
        "-i",
        audio_path,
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
        "-t",
        str(duration),
        output_path,
    ]

    dec_proc = subprocess.Popen(dec_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    enc_proc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    frame_bytes_len = WIDTH * HEIGHT * 3
    total_frames = max(1, int(duration * FPS))
    written_frames = 0

    try:
        _log(f"پردازش {total_frames} فریم آغاز شد...")
        for f_idx in range(total_frames):
            raw_frame = dec_proc.stdout.read(frame_bytes_len) if dec_proc.stdout else b""
            if not raw_frame or len(raw_frame) < frame_bytes_len:
                _log(f"اتمام یا توقف جریان فریم ورودی در فریم {f_idx}")
                break

            if enc_proc.poll() is not None or not enc_proc.stdin or enc_proc.stdin.closed:
                _log(f"فرآیند انکود ffmpeg در فریم {f_idx} زودتر بسته شد.")
                break

            frame = Image.frombytes("RGB", (WIDTH, HEIGHT), raw_frame).convert("RGBA")
            frame = Image.alpha_composite(frame, bottom_shadow)
            frame = Image.alpha_composite(frame, headphone_overlay)

            r_amp = rhythm_env[f_idx] if f_idx < len(rhythm_env) else 0.15
            v_amp = vocal_env[f_idx] if f_idx < len(vocal_env) else 0.15

            draw_symmetrical_dot_bar_equalizer(frame, f_idx, r_amp, v_amp, selected_palette)
            frame.paste(wm_block, (fixed_wm_x, fixed_wm_y), wm_block)

            try:
                enc_proc.stdin.write(frame.convert("RGB").tobytes())
                written_frames += 1
            except (BrokenPipeError, ValueError) as write_err:
                _log(f"توقف نوشتن روی stdin انکود در فریم {f_idx}: {write_err}")
                break

            if written_frames % 60 == 0 or written_frames == total_frames:
                _log(f"پیشرفت فریم‌ها: {written_frames}/{total_frames}")

        if dec_proc.stdout and not dec_proc.stdout.closed:
            dec_proc.stdout.close()
        if enc_proc.stdin and not enc_proc.stdin.closed:
            try:
                enc_proc.stdin.close()
            except ValueError:
                pass

        dec_err = ""
        if dec_proc.stderr:
            try:
                dec_err = dec_proc.stderr.read().decode("utf-8", errors="ignore").strip()
                dec_proc.stderr.close()
            except ValueError:
                pass

        try:
            dec_proc.wait(timeout=30)
        except Exception:
            pass

        enc_err = ""
        try:
            _, enc_err_bytes = enc_proc.communicate(timeout=60)
            enc_err = (enc_err_bytes or b"").decode("utf-8", errors="ignore").strip()
        except ValueError:
            if enc_proc.stderr:
                try:
                    enc_err = enc_proc.stderr.read().decode("utf-8", errors="ignore").strip()
                except ValueError:
                    pass

        try:
            enc_proc.wait(timeout=15)
        except Exception:
            pass

        rc = enc_proc.returncode
        file_ready = (
            written_frames > 0
            and os.path.exists(output_path)
            and os.path.getsize(output_path) > 0
        )

        if rc not in (0, None):
            _log(f"خطای انکود ffmpeg با کد {rc}: {enc_err[-400:]}")
            if rc == -9:
                return False, "خطا در ffmpeg (کد -9): رم کانتینر در لحظه انکود پر شد."
            if not file_ready:
                return False, f"خطا در ffmpeg (کد {rc}):\n{enc_err[-1000:]}"

        if not file_ready:
            _log(f"فایل خروجی ساخته نشد (rc={rc}). dec_err={dec_err[-300:]}")
            return False, f"فایل ویدئویی نهایی ساخته نشد.\n{dec_err[-500:]}"

        _log(f"ساخت ویدئو با موفقیت تمام شد ({written_frames} فریم، rc={rc}).")
        return True, f"ریلز {duration:.0f} ثانیه‌ای با قالب جدید و اکولایزر حساس به وکال آماده شد."

    except Exception as e:
        _log(f"استثنا در build_synced_reel: {e}")
        for p in (dec_proc, enc_proc):
            if p.poll() is None:
                p.kill()
        return False, f"خطا در ساخت ویدئو: {str(e)[:300]}"


# ============================================================
# بخش جدید: ساخت اکولایزر خالی با پس‌زمینه مشکی مطلق برای کپ‌کات
# ============================================================


def render_hd_black_equalizer_frame(
    f_idx: int,
    rhythm_amp: float,
    vocal_amp: float,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
    width: int = EQ_ONLY_WIDTH,
    height: int = EQ_ONLY_HEIGHT,
) -> Image.Image:
    """
    رندر یک فریم اکولایزر HD روی پس‌زمینه مشکی مطلق (#000000):
    - قله اصلی پرقدرت و حساس به وکال در مرکز
    - دو قله کوچک‌تر و قرینه در طرفین قله اصلی
    - کناره‌های چپ و راست عملاً بی‌حرکت (نقطه‌های ریز + خطوط افقی محوشونده)
    """
    core_col, glow_col = palette

    bg = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    main_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    draw_glow = ImageDraw.Draw(glow_layer)
    draw_main = ImageDraw.Draw(main_layer)

    center_y = height // 2
    pad_x = 46
    wing_len = 96

    # خطوط افقی بسیار ظریف و محوشونده در منتهاالیه چپ و راست
    for dx in range(wing_len):
        t = dx / max(1, wing_len - 1)
        alpha = int(135 * (t ** 1.45))
        col = (core_col[0], core_col[1], core_col[2], alpha)
        lx = pad_x + dx
        rx = width - 1 - pad_x - dx
        draw_main.line([(lx, center_y), (lx, center_y + 1)], fill=col)
        draw_main.line([(rx, center_y), (rx, center_y + 1)], fill=col)

    # محدوده میله‌ها و نقطه‌های متقارن
    inner_start = pad_x + wing_len + 14
    inner_end = width - pad_x - wing_len - 14
    inner_w = inner_end - inner_start
    bar_count = 57  # عدد فرد برای تقارن دقیق حول میله وسط
    step_x = inner_w / max(1, bar_count - 1)

    max_half_h = int(height * 0.39)
    phase = f_idx * 0.20

    for i in range(bar_count):
        # u از -1.0 (چپ) تا +1.0 (راست)؛ 0.0 دقیقاً مرکز
        u = (i / max(1, bar_count - 1)) * 2.0 - 1.0
        abs_u = abs(u)
        x = int(round(inner_start + i * step_x))

        # کناره‌های بیرونی: نقطه‌های ریزِ کاملاً ثابت و محوشونده (عملاً بدون حرکت)
        if abs_u > 0.65:
            fade = max(0.20, 1.0 - (abs_u - 0.65) / 0.37)
            dot_alpha = int(205 * fade)
            draw_main.ellipse(
                (x - 1, center_y - 1, x + 2, center_y + 2),
                fill=(core_col[0], core_col[1], core_col[2], dot_alpha),
            )
            continue

        # پروفیل سه‌قله‌ای: قله اصلی وسط + دو قله کوچک‌تر قرینه در دو طرف
        center_peak = math.exp(-((abs_u / 0.165) ** 2))
        side_peak = 0.48 * math.exp(-(((abs_u - 0.44) / 0.115) ** 2))
        profile = center_peak + side_peak

        # حساسیت بسیار بالا به وکال در قله وسط و ترکیب وکال/ریتم در قله‌های جانبی
        vocal_weight = 0.86 if abs_u < 0.28 else 0.66
        rhythm_weight = 1.0 - vocal_weight
        energy = vocal_amp * vocal_weight + rhythm_amp * rhythm_weight

        # موج زنده و روان
        ripple = 0.74 + 0.26 * abs(math.sin(phase - abs_u * 8.2))
        half_h = int(max_half_h * profile * (0.12 + energy * 1.08) * ripple)
        half_h = max(2, min(max_half_h, half_h))

        # ضخامت میله‌ها (کمی پررنگ‌تر در مرکز، ظریف‌تر در کناره‌ها)
        if abs_u < 0.22:
            half_w = 2
            radius = 2
        else:
            half_w = 1
            radius = 1

        y1 = center_y - half_h
        y2 = center_y + half_h

        # هاله نوری نرم پشت میله‌های فعال
        glow_a = int(min(200, 75 + energy * 125) * min(1.0, profile + 0.15))
        draw_glow.rounded_rectangle(
            (x - half_w - 2, y1 - 2, x + half_w + 2, y2 + 2),
            radius=radius + 2,
            fill=(glow_col[0], glow_col[1], glow_col[2], glow_a),
        )

        # میله اصلی با سرِ کاملاً گرد و تیز
        draw_main.rounded_rectangle(
            (x - half_w, y1, x + half_w, y2),
            radius=radius,
            fill=(core_col[0], core_col[1], core_col[2], 252),
        )

    glow_blurred = glow_layer.filter(ImageFilter.GaussianBlur(radius=7))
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
    """
    خروجی اکولایزر خالی با پس‌زمینه مشکی مطلق (#000000) فقط روی موزیک انتخاب‌شده،
    مناسب برای استفاده مستقیم روی کپ‌کات با حالت Splice -> Lighten.
    اگر start_str و end_str ارسال نشود، از ابتدای موزیک تا انتها (حداکثر ۶۰ ثانیه) خروجی می‌گیرد.
    """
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

    # پیش‌فرض: سفید خالص با هاله سفید-گرم بسیار ملایم (مشابه طرح مرجع)
    if use_random_palette:
        selected_palette = random.choice(RANDOM_EQ_PALETTES)
    else:
        selected_palette = ((255, 255, 255), (255, 232, 224))

    _log(f"شروع ساخت اکولایزر مشکی HD ({duration:.1f}s @ {EQ_ONLY_FPS}fps)")

    rhythm_env, vocal_env = extract_rhythm_and_vocal_envelopes(
        audio_path, start_sec, duration, EQ_ONLY_FPS
    )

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
        f"{EQ_ONLY_WIDTH}x{EQ_ONLY_HEIGHT}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(EQ_ONLY_FPS),
        "-i",
        "-",
        "-ss",
        str(start_sec),
        "-t",
        str(duration),
        "-i",
        audio_path,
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
        "15",
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-t",
        str(duration),
        output_path,
    ]

    enc_proc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    total_frames = max(1, int(duration * EQ_ONLY_FPS))
    written_frames = 0

    try:
        for f_idx in range(total_frames):
            if enc_proc.poll() is not None or not enc_proc.stdin or enc_proc.stdin.closed:
                _log(f"انکود اکولایزر در فریم {f_idx} زودتر متوقف شد.")
                break

            r_amp = rhythm_env[f_idx] if f_idx < len(rhythm_env) else 0.12
            v_amp = vocal_env[f_idx] if f_idx < len(vocal_env) else 0.12

            frame_rgb = render_hd_black_equalizer_frame(
                f_idx=f_idx,
                rhythm_amp=r_amp,
                vocal_amp=v_amp,
                palette=selected_palette,
                width=EQ_ONLY_WIDTH,
                height=EQ_ONLY_HEIGHT,
            )

            try:
                enc_proc.stdin.write(frame_rgb.tobytes())
                written_frames += 1
            except (BrokenPipeError, ValueError) as write_err:
                _log(f"خطای نوشتن فریم {f_idx}: {write_err}")
                break

        if enc_proc.stdin and not enc_proc.stdin.closed:
            try:
                enc_proc.stdin.close()
            except ValueError:
                pass

        enc_err = ""
        try:
            _, enc_err_bytes = enc_proc.communicate(timeout=60)
            enc_err = (enc_err_bytes or b"").decode("utf-8", errors="ignore").strip()
        except ValueError:
            if enc_proc.stderr:
                try:
                    enc_err = enc_proc.stderr.read().decode("utf-8", errors="ignore").strip()
                except ValueError:
                    pass

        rc = enc_proc.returncode
        file_ready = (
            written_frames > 0
            and os.path.exists(output_path)
            and os.path.getsize(output_path) > 0
        )

        if rc not in (0, None):
            if rc == -9:
                return False, "خطا در ffmpeg (کد -9): رم کانتینر پر شد."
            if not file_ready:
                return False, f"خطا در ساخت اکولایزر (کد {rc}):\n{enc_err[-800:]}"

        if not file_ready:
            return False, "فایل ویدئویی اکولایزر ساخته نشد."

        _log(f"ساخت اکولایزر مشکی HD تمام شد ({written_frames} فریم).")
        return True, f"اکولایزر مشکی HD ({duration:.0f} ثانیه | 30fps) آماده شد."

    except Exception as e:
        _log(f"استثنا در build_black_eq_video: {e}")
        if enc_proc.poll() is None:
            enc_proc.kill()
        return False, f"خطا در ساخت اکولایزر: {str(e)[:300]}"
