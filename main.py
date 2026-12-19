import os
import sys
import json
import base64
import asyncio
import re
import io
import random
import subprocess
from datetime import datetime, timezone, timedelta
import aiohttp
from aiohttp import web
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.types import DocumentAttributeAudio, InputMediaUploadedPhoto
from telethon.tl.functions.messages import SendMediaRequest
from mutagen.mp3 import MP3
from mutagen.id3 import ID3, TIT2, TPE1, COMM, APIC
from PIL import Image

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def log(msg):
    now_str = datetime.now(IRAN_TZ).strftime('%Y-%m-%d %H:%M:%S')
    print(f"[{now_str}] {msg}", flush=True)


log("Starting remix-poster script...")

API_ID = int(os.getenv('API_ID', '2040'))
API_HASH = os.getenv('API_HASH', 'b18441a1ff607e10a989891a5462e627')
BOT_TOKEN = os.getenv('BOT_TOKEN', '')
STRING_SESSION = os.getenv('STRING_SESSION', '')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '').strip()

# تنظیمات هوش مصنوعی جایگزین (قابل تنظیم با متغیر محیطی یا استفاده از لیست پیش‌فرض سریع)
FALLBACK_AI_API_KEY = os.getenv('FALLBACK_AI_API_KEY', '').strip()
FALLBACK_AI_BASE_URL = os.getenv('FALLBACK_AI_BASE_URL', 'https://api.groq.com/openai/v1').strip().rstrip('/')
FALLBACK_AI_MODEL = os.getenv('FALLBACK_AI_MODEL', 'llama-3.3-70b-versatile').strip()

FALLBACK_AI_API_KEY_2 = os.getenv('FALLBACK_AI_API_KEY_2', '').strip()
FALLBACK_AI_BASE_URL_2 = os.getenv('FALLBACK_AI_BASE_URL_2', 'https://openrouter.ai/api/v1').strip().rstrip('/')
FALLBACK_AI_MODEL_2 = os.getenv('FALLBACK_AI_MODEL_2', 'openrouter/free').strip()

# حداکثر تعداد تلاش سریع هوش مصنوعی اصلی پیش از سوییچ به زنجیره جایگزین
AI_MAX_ATTEMPTS = int(os.getenv('AI_MAX_ATTEMPTS', '2'))

# ==========================================
# تنظیمات کانال مقصد و حالت تست
# ==========================================
TEST_MODE = os.getenv('TEST_MODE', 'false').lower() == 'true'
TEST_CHANNEL = '@xibopay'
MAIN_CHANNEL = os.getenv('TARGET_CHANNEL', '@remixiyu')

TARGET_CHANNEL = TEST_CHANNEL if TEST_MODE else MAIN_CHANNEL
PROXY_CHANNEL = 'iRoProxy'

log(f"Mode: {'TEST' if TEST_MODE else 'PRODUCTION'} | Target Channel: {TARGET_CHANNEL}")

# جدول زمان‌بندی: ۱۴:۰۰ ظهر، ۲۰:۰۰ شب، ۰۰:۰۰ بامداد
SCHEDULE_CONFIG = {
    (14, 0): False,   # ۱۴:۰۰ ظهر -> ۲ دمو و ۲ موزیک کامل
    (20, 0): True,    # ۲۰:۰۰ شب -> عکس + ۲ دمو و ۲ موزیک کامل
    (0, 0): True,     # ۰۰:۰۰ بامداد -> عکس + ۲ دمو و ۲ موزیک کامل
}

# لیست کانال‌های موزیک به ترتیب اولویت (ahnGamw از لینک دعوت t.imem.me اضافه شد)
SOURCE_MUSIC_CHANNELS = [
    'ReMiXeQofli',
    'ahnGamw',
    'urap_ufarsi',
    'PLAYVIBES',
    'rapgamenews',
    'EXTASYMinD',
    'melody9',
    'resanejavon',
    'RiMixaM',
    'Remix',
]
FOREIGN_MUSIC_CHANNEL = 'DEEPHOUSEMUZIX'

# لیست کانال‌های عکس‌دار
SOURCE_PHOTO_CHANNELS = [
    'ahnGamw',
    'PLAYVIBES'
]

# جملات کوتاه، حسی و ترغیب‌کننده برای نگه داشتن و گوش دادن به موزیک
FALLBACK_MUSIC_CAPTIONS = [
    "حیفِ رد کردنشه، نگهش دار 🤍",
    "اینو بذار تو لیستِ خاص‌هات 🎧",
    "حال‌وهواش ارزش گوش دادن داره ✨",
    "نگه‌دارش برای لحظه‌های دلخواهت 🌙",
    "وایبش ته دلت می‌مونه، سیو کن 🖤",
    "این ترک رو از دست نده 🔥",
    "همراهِ لحظه‌های نابِ تو می‌شه 💫",
    "فقط کافیه پلی کنی و ببری 🎶"
]

COVER_PATH = "cover.png"
SEEN_FILE = "seen_tracks.txt"
SEEN_PHOTOS_FILE = "seen_photos.txt"
LAST_SLOT_FILE = "last_slot.txt"

user_client = TelegramClient(StringSession(STRING_SESSION), API_ID, API_HASH)
bot_client = TelegramClient('bot_session', API_ID, API_HASH)

MUSIC_QUEUE = []
PHOTO_QUEUE = []
SEEN_TRACKS = set()
SEEN_CANONICAL_TRACKS = set()
SEEN_PHOTOS = set()
CACHED_GEMINI_MODEL = None
RECENT_CAPTIONS = []

if os.path.exists(SEEN_FILE):
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            for line in f:
                val = line.strip()
                if val:
                    SEEN_TRACKS.add(val)
        log(f"Loaded {len(SEEN_TRACKS)} tracks from history.")
    except Exception as e:
        log(f"Storage Music Error: {e}")

if os.path.exists(SEEN_PHOTOS_FILE):
    try:
        with open(SEEN_PHOTOS_FILE, "r", encoding="utf-8") as f:
            SEEN_PHOTOS = set(line.strip() for line in f if line.strip())
        log(f"Loaded {len(SEEN_PHOTOS)} photos from history.")
    except Exception as e:
        log(f"Storage Photo Error: {e}")


def normalize_persian_arabic(text: str) -> str:
    if not text:
        return ""
    replacements = {
        "ي": "ی",
        "ى": "ی",
        "ك": "ک",
        "ة": "ه",
        "ؤ": "و",
        "إ": "ا",
        "أ": "ا",
        "آ": "ا",
        "\u200c": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text


def canonicalize_track_key(title: str) -> str:
    """تبدیل نام موزیک به فرم استاندارد برای تشخیص آهنگ‌های مشابه با نام متفاوت."""
    if not title:
        return ""
    text = normalize_persian_arabic(title.lower())
    text = re.sub(r'@[A-Za-z0-9_\u0600-\u06FF]+', ' ', text)
    text = re.sub(r'https?://\S+|t\.me/\S+|www\.\S+', ' ', text)
    text = re.sub(r'[\(\[\{].*?[\)\]\}]', ' ', text)
    noise_words = {
        "remix", "rmx", "org", "original", "version", "ver", "edit", "vip",
        "slowed", "reverb", "bass", "boosted", "club", "radio", "mix",
        "320", "128", "kbps", "mp3", "music", "track", "ریمیکس", "ورژن",
        "ادیت", "بیس", "اسلو", "موزیک", "اهنگ", "آهنگ", "کانال", "تلگرام"
    }
    tokens = re.findall(r'[a-z0-9\u0600-\u06FF]+', text)
    filtered = [tok for tok in tokens if tok not in noise_words and len(tok) > 1]
    if not filtered:
        filtered = [tok for tok in tokens if tok not in noise_words]
    return " ".join(filtered)


def is_similar_to_seen_track(raw_title: str, clean_title: str) -> bool:
    """بررسی شباهت نام موزیک با موزیک‌های قبلی حتی وقتی نام‌ها کمی متفاوت باشند."""
    canon = canonicalize_track_key(clean_title or raw_title)
    if not canon:
        return False

    if canon in SEEN_CANONICAL_TRACKS:
        return True

    canon_compact = re.sub(r'\s+', '', canon)
    for seen_canon in SEEN_CANONICAL_TRACKS:
        if len(seen_canon) < 3:
            continue
        seen_compact = re.sub(r'\s+', '', seen_canon)
        if canon == seen_canon:
            return True
        if len(canon_compact) >= 4 and len(seen_compact) >= 4:
            if canon_compact in seen_compact or seen_compact in canon_compact:
                shorter = min(len(canon_compact), len(seen_compact))
                longer = max(len(canon_compact), len(seen_compact))
                if shorter / longer >= 0.65:
                    return True

        words_a = set(canon.split())
        words_b = set(seen_canon.split())
        if words_a and words_b:
            overlap = len(words_a & words_b)
            union = len(words_a | words_b)
            if overlap >= 2 and (overlap / union) >= 0.60:
                return True

    return False


def register_seen_track_keys(*keys: str):
    for k in keys:
        if k:
            SEEN_TRACKS.add(k)
            c = canonicalize_track_key(k)
            if c:
                SEEN_CANONICAL_TRACKS.add(c)


def save_seen_track(track_key: str):
    if not track_key:
        return
    register_seen_track_keys(track_key)
    try:
        with open(SEEN_FILE, "a", encoding="utf-8") as f:
            f.write(f"{track_key}\n")
    except Exception as e:
        log(f"Save Music Key Error: {e}")


def save_seen_photo(photo_key: str):
    if not photo_key:
        return
    SEEN_PHOTOS.add(photo_key)
    if TEST_MODE:
        return
    try:
        with open(SEEN_PHOTOS_FILE, "a", encoding="utf-8") as f:
            f.write(f"{photo_key}\n")
    except Exception as e:
        log(f"Save Photo Key Error: {e}")


def get_last_processed_slot():
    if os.path.exists(LAST_SLOT_FILE):
        try:
            with open(LAST_SLOT_FILE, "r", encoding="utf-8") as f:
                return f.read().strip()
        except Exception:
            pass
    return ""


def set_last_processed_slot(slot_key: str):
    if TEST_MODE:
        return
    try:
        with open(LAST_SLOT_FILE, "w", encoding="utf-8") as f:
            f.write(slot_key)
    except Exception as e:
        log(f"Save Slot Error: {e}")


def clean_track_name(title):
    if not title:
        return "Remix"
    title = normalize_persian_arabic(title)
    title = re.sub(r'@[A-Za-z0-9_\u0600-\u06FF]+', '', title)
    title = re.sub(r'https?://\S+|t\.me/\S+', '', title, flags=re.IGNORECASE)
    title = re.sub(r'[\(\[\{].*?[\)\]\}]', '', title)
    title = re.sub(r'\s{2,}', ' ', title).strip(" -–—|_")
    return title.strip() or "Remix"


KNOWN_SOURCE_CHANNELS = {
    'remixeqofli', 'urap_ufarsi', 'urapufarsi', 'urap', 'ufarsi', 'melody9',
    'resanejavon', 'remixam', 'remix', 'playvibes', 'rapgamenews', 'extasymind',
    'deephousemuzix', 'ahngamw', 'repfrasi', 'xibopay', 'iroproxy'
}


def is_promotional_or_channel_tag(text: str) -> bool:
    """تشخیص دقیق آیدی کانال‌ها، کلمات تبلیغاتی و کانال‌های منبع."""
    if not text:
        return True
    normalized = normalize_persian_arabic(text.strip()).lower()
    if not normalized:
        return True

    tokens = re.findall(r'[a-z0-9_\u0600-\u06FF]+', normalized)
    compact = re.sub(r'[^a-z0-9\u0600-\u06FF]', '', normalized)

    if any(tok in KNOWN_SOURCE_CHANNELS for tok in tokens) or compact in KNOWN_SOURCE_CHANNELS:
        return True

    if any(k in compact for k in ('telegram', 'تلگرام', 'کانال', 'چنل', 'ایدی', 'آیدی', 'repfrasi', 'urapufarsi')):
        return True

    promo_pattern = (
        r'(?:https?://|t\.me/|telegram\.me/|tg://|@|www\.'
        r'|(?:^|[\s._-])(?:tel|tele|telegram|channel|ch|id|bot|proxy|music|remix|mp3|ir|com|org|net|me|co)(?:$|[\s._-])'
        r'|تلگرام|کانال|ایدی|آیدی|چنل|ریمیکس)'
    )
    return bool(re.search(promo_pattern, normalized, re.IGNORECASE))


def get_clean_artist_or_channel_label(performer: str, main_channel_username: str) -> str:
    """
    اگر نام واقعی خواننده/آرتیست تشخیص داده شود همان را برمی‌گرداند؛
    در غیر این صورت (اگر آیدی کانال دیگر، تلگرام، tel، repfrasi، URAP UfARsI و... باشد) t.me/<کانال_اصلی> برمی‌گرداند.
    """
    clean_main = (main_channel_username or 'remixiyu').lstrip('@').strip()
    fallback_label = f"t.me/{clean_main}"

    if not performer or is_promotional_or_channel_tag(performer):
        return fallback_label

    cleaned = normalize_persian_arabic(performer)
    cleaned = re.sub(r'@[A-Za-z0-9_\u0600-\u06FF]+', ' ', cleaned)
    cleaned = re.sub(r'https?://\S+|t\.me/\S+|telegram\.me/\S+', ' ', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r'(?:^|[\s._-])(?:tel|tele|telegram|channel|ch|id|bot|proxy|music|remix)(?:$|[\s._-])|تلگرام|کانال|ایدی|آیدی|چنل|ریمیکس',
        ' ',
        cleaned,
        flags=re.IGNORECASE,
    )

    parts = [
        p for p in re.split(r'\s+', cleaned.strip())
        if p and not is_promotional_or_channel_tag(p)
    ]
    cleaned = ' '.join(parts).strip(" -–—|/\\.,:;")

    if not cleaned or is_promotional_or_channel_tag(cleaned):
        return fallback_label

    return cleaned


def register_caption_and_return(caption: str) -> str:
    first_line = next((ln.strip() for ln in caption.splitlines() if ln.strip()), "")
    if not first_line:
        return pick_fallback_caption()
    RECENT_CAPTIONS.append(first_line)
    if len(RECENT_CAPTIONS) > 15:
        RECENT_CAPTIONS[:] = RECENT_CAPTIONS[-15:]
    return first_line


def pick_fallback_caption() -> str:
    available = [c for c in FALLBACK_MUSIC_CAPTIONS if c not in RECENT_CAPTIONS[-4:]]
    chosen = random.choice(available or FALLBACK_MUSIC_CAPTIONS)
    RECENT_CAPTIONS.append(chosen)
    if len(RECENT_CAPTIONS) > 15:
        RECENT_CAPTIONS[:] = RECENT_CAPTIONS[-15:]
    return chosen


def create_light_sample_for_ai(source_audio_path: str) -> str:
    """ساخت یک برش ۱۰ ثانیه‌ای کم‌حجم از فایل صوتی برای ارسال سریع به هوش مصنوعی."""
    sample_path = source_audio_path + ".ai_sample.ogg"
    try:
        cmd = [
            "ffmpeg", "-y",
            "-i", source_audio_path,
            "-t", "10",
            "-vn",
            "-c:a", "libopus",
            "-b:a", "24k",
            "-ar", "16000",
            "-ac", "1",
            sample_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode == 0 and os.path.exists(sample_path) and os.path.getsize(sample_path) > 0:
            return sample_path
    except Exception:
        pass
    if os.path.exists(sample_path):
        try:
            os.remove(sample_path)
        except Exception:
            pass
    return source_audio_path


def build_vibe_prompt(track_name: str, artist_name: str, is_audio_included: bool) -> str:
    avoid_block = ""
    if RECENT_CAPTIONS:
        recent_str = "\n".join(f"- {c}" for c in RECENT_CAPTIONS[-10:])
        avoid_block = (
            "\nجملات زیر اخیراً استفاده شده‌اند؛ اکیداً این جملات یا ساختار مشابه آن‌ها را تکرار نکن:\n"
            f"{recent_str}\n"
        )

    source_hint = (
        "ملاک اصلی تو فقط خودِ صدا، لحن خواننده، متن شعر و فضای واقعی فایل صوتی است.\n"
        if is_audio_included else
        "بر اساس نام و فضای ترک، یک جمله وایبی و حسی بساز.\n"
    )

    artist_hint = f" و هنرمند «{artist_name}»" if artist_name and not is_promotional_or_channel_tag(artist_name) else ""

    return (
        f"این ترک یک ریمیکس/آهنگ با عنوان «{track_name}»{artist_hint} است.\n"
        f"{source_hint}"
        "خروجی را دقیقاً به صورت یک JSON معتبر با این فیلدها برگردان:\n"
        '{\n'
        '  "mood": "حس و فضای واقعی صدا (مثلاً gym/workout, energetic, nostalgic, dark, romantic, chill)",\n'
        '  "confidence": "high یا low",\n'
        '  "caption": "یک جمله کوتاه، حسی، کاملاً هماهنگ با وایب واقعی آهنگ و ترغیب‌کننده برای گوش دادن/نگه داشتن آن (۳ تا ۶ کلمه) با فقط ۱ ایموجی در انتها"\n'
        '}\n\n'
        "قوانین بسیار مهم برای caption:\n"
        "- باید دقیقاً با فضای واقعی صدا جور در بیاید؛ مثلاً اگر حال‌وهوای باشگاهی و پرانرژی دارد، در همان حال‌وهوای باشگاه و حرکت بنویس؛ اگر شبانه و خلوت است، در همان فضا بنویس.\n"
        "- هم حال‌وهوای حسی آهنگ را نشان بدهد و هم مخاطب را به صورت لطیف و بی‌تکلف برای گوش دادن و نگه داشتن فایل ترغیب کند.\n"
        "- از اصطلاحات فنی مثل «ضرب‌آهنگ»، «ریتم»، «بیت»، «تمپو»، «انرژی مطلق» و نقد موسیقی استفاده نکن.\n"
        "- از هشتگ و برچسب‌های کلیشه‌ای مثل «فاز سنگین» یا «فاز دور دور» استفاده نکن.\n"
        "- جمله کوتاه باشد (۳ تا ۶ کلمه، زیر ۳۵ کاراکتر) تا در ۱ خط مرتب جا بگیرد و دقیقاً فقط ۱ ایموجی در انتها داشته باشد.\n"
        "- هر بار یک جمله تازه و متفاوت بساز و جملات تکراری ننویس.\n"
        "- اگر از حس آهنگ مطمئن نبودی، confidence را low بگذار و یک جمله کوتاه و خنثی بنویس."
        f"{avoid_block}"
    )


def parse_ai_json_caption(raw_text: str) -> str:
    if not raw_text:
        return ""
    cleaned = re.sub(r'^```(?:json)?\s*', '', raw_text.strip())
    cleaned = re.sub(r'\s*```$', '', cleaned).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            confidence = str(parsed.get("confidence", "high")).lower()
            caption = str(parsed.get("caption", "")).strip()
            mood = str(parsed.get("mood", "")).strip()
            log(f"AI Vibe Analysis -> mood: {mood}, confidence: {confidence}, caption: {caption}")
            if confidence != "low" and caption:
                return next((ln.strip() for ln in caption.splitlines() if ln.strip()), "")
            return ""
    except Exception:
        pass

    match = re.search(r'"caption"\s*:\s*"([^"]+)"', cleaned)
    if match:
        return match.group(1).strip()
    return next((ln.strip() for ln in cleaned.splitlines() if ln.strip() and not ln.strip().startswith('{')), "")


async def get_candidate_gemini_models(session: aiohttp.ClientSession) -> list:
    list_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
    candidates = []
    try:
        async with session.get(list_url, timeout=aiohttp.ClientTimeout(total=8)) as resp:
            if resp.status == 200:
                data = await resp.json()
                models = data.get("models") or []
                valid_names = [
                    m.get("name", "").replace("models/", "")
                    for m in models
                    if "generateContent" in (m.get("supportedGenerationMethods") or [])
                    and "2.5-flash-lite" not in m.get("name", "").lower()
                ]
                flash_models = [n for n in valid_names if "flash" in n.lower()]
                flash_models.sort(key=lambda x: (
                    0 if "lite" in x else (1 if "latest" in x else 2),
                    x
                ))
                candidates = flash_models + [n for n in valid_names if n not in flash_models]
    except Exception as e:
        log(f"List Models Exception ({type(e).__name__}): {repr(e)}")

    default_list = ["gemini-flash-lite-latest", "gemini-flash-latest"]
    if CACHED_GEMINI_MODEL and "2.5-flash-lite" not in CACHED_GEMINI_MODEL:
        return [CACHED_GEMINI_MODEL] + [m for m in (candidates or default_list) if m != CACHED_GEMINI_MODEL]
    return candidates or default_list


def build_fallback_ai_chain() -> list:
    """ساخت زنجیره چندگانه هوش مصنوعی جایگزین به ترتیب اولویت و سرعت."""
    chain = []
    if FALLBACK_AI_API_KEY and FALLBACK_AI_BASE_URL:
        chain.append({
            "name": "PrimaryFallback",
            "api_key": FALLBACK_AI_API_KEY,
            "base_url": FALLBACK_AI_BASE_URL,
            "model": FALLBACK_AI_MODEL or "llama-3.3-70b-versatile",
        })
        if "groq.com" in FALLBACK_AI_BASE_URL:
            chain.append({
                "name": "GroqFast8B",
                "api_key": FALLBACK_AI_API_KEY,
                "base_url": FALLBACK_AI_BASE_URL,
                "model": "llama-3.1-8b-instant",
            })

    if FALLBACK_AI_API_KEY_2 and FALLBACK_AI_BASE_URL_2:
        chain.append({
            "name": "SecondaryFallback",
            "api_key": FALLBACK_AI_API_KEY_2,
            "base_url": FALLBACK_AI_BASE_URL_2,
            "model": FALLBACK_AI_MODEL_2 or "openrouter/free",
        })

    return chain


async def try_fallback_ai_chain(session: aiohttp.ClientSession, track_name: str, artist_name: str) -> str:
    """امتحان پشت‌سرهم چند هوش مصنوعی جایگزین با تایم‌اوت کوتاه تا اسلات زمانی معطل نشود."""
    chain = build_fallback_ai_chain()
    if not chain:
        return ""

    prompt = build_vibe_prompt(track_name, artist_name, is_audio_included=False)
    for item in chain:
        url = f"{item['base_url']}/chat/completions"
        headers = {
            "Authorization": f"Bearer {item['api_key']}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": item["model"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.85,
            "max_tokens": 120,
        }
        try:
            async with session.post(url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=7)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    choices = data.get("choices") or []
                    if choices:
                        content = ((choices[0].get("message") or {}).get("content") or "").strip()
                        cap = parse_ai_json_caption(content)
                        if cap:
                            log(f"Fallback AI succeeded ({item['name']} / {item['model']}): {cap}")
                            return cap
                else:
                    err_txt = await resp.text()
                    log(f"Fallback AI HTTP {resp.status} ({item['name']}): {err_txt[:140]}")
        except Exception as e:
            log(f"Fallback AI Error ({item['name']} - {type(e).__name__}): {repr(e)}")

    return ""


async def generate_ai_music_description(audio_file_path: str, track_name: str, artist_name: str) -> str:
    """تلاش محدود و سریع روی Gemini؛ در صورت عدم نتیجه، زنجیره هوش مصنوعی جایگزین و سپس جملات ترغیب‌کننده."""
    global CACHED_GEMINI_MODEL

    if not os.path.exists(audio_file_path):
        return pick_fallback_caption()

    sample_path = create_light_sample_for_ai(audio_file_path)
    cleanup_sample = (sample_path != audio_file_path)

    try:
        file_size = os.path.getsize(sample_path)
        if file_size <= 0 or file_size > 5 * 1024 * 1024:
            return pick_fallback_caption()

        ext = os.path.splitext(sample_path)[1].lower()
        mime_map = {
            ".mp3": "audio/mp3",
            ".ogg": "audio/ogg",
            ".opus": "audio/ogg",
            ".wav": "audio/wav",
            ".m4a": "audio/mp4",
        }
        mime_type = mime_map.get(ext, "audio/ogg")

        with open(sample_path, "rb") as f:
            b64_audio = base64.b64encode(f.read()).decode("ascii")

        prompt = build_vibe_prompt(track_name, artist_name, is_audio_included=True)
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": b64_audio,
                            }
                        },
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.85,
                "maxOutputTokens": 180,
                "responseMimeType": "application/json",
            },
        }

        connector = aiohttp.TCPConnector(limit=4, force_close=True)
        async with aiohttp.ClientSession(connector=connector) as session:
            if GEMINI_API_KEY:
                models_to_try = await get_candidate_gemini_models(session)
                max_tries = max(1, min(AI_MAX_ATTEMPTS, len(models_to_try)))

                for model_name in models_to_try[:max_tries]:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
                    try:
                        async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                            if resp.status == 200:
                                CACHED_GEMINI_MODEL = model_name
                                data = await resp.json()
                                candidates = data.get("candidates") or []
                                if candidates:
                                    parts = ((candidates[0].get("content") or {}).get("parts")) or []
                                    raw_text = " ".join(
                                        p.get("text", "") for p in parts
                                        if isinstance(p, dict) and p.get("text")
                                    ).strip()
                                    cap = parse_ai_json_caption(raw_text)
                                    if cap:
                                        return register_caption_and_return(cap)
                            else:
                                err_body = await resp.text()
                                log(f"AI HTTP {resp.status} ({model_name}): {err_body[:150]}")
                                if CACHED_GEMINI_MODEL == model_name:
                                    CACHED_GEMINI_MODEL = None
                    except Exception as req_err:
                        log(f"AI Attempt Error ({model_name} - {type(req_err).__name__}): {repr(req_err)}")
                        if CACHED_GEMINI_MODEL == model_name:
                            CACHED_GEMINI_MODEL = None

            log("Primary AI did not reach result in time; trying fallback AI chain...")
            fallback_ai_cap = await try_fallback_ai_chain(session, track_name, artist_name)
            if fallback_ai_cap:
                return register_caption_and_return(fallback_ai_cap)

    except Exception as e:
        log(f"AI Music Description Error ({type(e).__name__}): {repr(e)}")
    finally:
        if cleanup_sample and os.path.exists(sample_path):
            try:
                os.remove(sample_path)
            except Exception:
                pass

    return pick_fallback_caption()


async def ensure_connection():
    if not user_client.is_connected():
        try:
            await user_client.connect()
        except Exception as e:
            log(f"Reconnect Error: {e}")


async def load_history_from_target():
    global SEEN_TRACKS, SEEN_PHOTOS
    blocked_keywords = [
        "halet khobe",
        "khodam miam mibaramet",
        "ghatle amd",
        "ghahvei",
        "khakestari",
        "sekte",
        "afserdegi",
        "adam barfi",
        "akharin shab"
    ]
    for b in blocked_keywords:
        register_seen_track_keys(b)

    for existing in list(SEEN_TRACKS):
        register_seen_track_keys(existing)

    if TEST_MODE:
        log("TEST_MODE active: skipping target channel history sync for faster test.")
        return

    try:
        log(f"Syncing recent tracks & photos from destination channel {TARGET_CHANNEL}...")
        t_count = 0
        p_count = 0
        async for msg in user_client.iter_messages(TARGET_CHANNEL, limit=300):
            if msg.audio:
                register_seen_track_keys(f"doc_{msg.audio.id}")
                for attr in msg.audio.attributes:
                    if isinstance(attr, DocumentAttributeAudio):
                        t = clean_track_name(attr.title or "").lower()
                        if t:
                            register_seen_track_keys(t, f"{t}_{attr.duration or 0}")
                            t_count += 1
            if msg.text:
                for line in msg.text.splitlines():
                    if "name:" in line.lower():
                        cleaned_line = clean_track_name(line.split(":")[-1]).lower()
                        if cleaned_line:
                            register_seen_track_keys(cleaned_line)
                            t_count += 1

            if msg.photo:
                SEEN_PHOTOS.add(f"photo_id_{msg.photo.id}")
                p_count += 1
            elif msg.media and hasattr(msg.media, 'photo') and msg.media.photo:
                SEEN_PHOTOS.add(f"photo_id_{msg.media.photo.id}")
                p_count += 1

        log(f"Successfully locked {t_count} tracks and {p_count} photos from channel history.")
    except Exception as e:
        log(f"Target History Sync Error: {e}")


async def get_latest_proxy():
    try:
        await ensure_connection()
        async for msg in user_client.iter_messages(PROXY_CHANNEL, limit=5):
            if msg.buttons:
                for row in msg.buttons:
                    for btn in row:
                        if btn.url and ('proxy?' in btn.url):
                            link = btn.url
                            if link.startswith('https://t.me/proxy?'):
                                link = link.replace('https://t.me/proxy?', 'tg://proxy?')
                            return link

            if msg.entities:
                for ent, text in msg.get_entities_text():
                    if hasattr(ent, 'url') and ent.url and ('proxy?' in ent.url):
                        link = ent.url
                        if link.startswith('https://t.me/proxy?'):
                            link = link.replace('https://t.me/proxy?', 'tg://proxy?')
                        return link

            if msg.text:
                found = re.findall(r'(?:https?://t\.me/proxy\?|tg://proxy\?)[^\s<>"\'`]+', msg.text)
                if found:
                    link = found[0]
                    if link.startswith('https://t.me/proxy?'):
                        link = link.replace('https://t.me/proxy?', 'tg://proxy?')
                    return link
    except Exception as e:
        log(f"Proxy Fetch Error: {e}")

    return "https://t.me/iRoProxy"


def update_metadata_and_cover(file_path, title, artist, cover_file):
    try:
        fixed_path = file_path + ".fixed.mp3"
        repair_cmd = [
            "ffmpeg", "-y", "-i", file_path,
            "-codec:a", "copy",
            "-map_metadata", "-1",
            fixed_path
        ]
        res = subprocess.run(repair_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode == 0 and os.path.exists(fixed_path):
            os.replace(fixed_path, file_path)

        try:
            audio = MP3(file_path, ID3=ID3)
        except Exception:
            audio = MP3(file_path)
            audio.add_tags()

        if audio.tags is None:
            audio.add_tags()

        audio.tags.delall('APIC')
        clean_channel = TARGET_CHANNEL.replace('@', '').replace('https://t.me/', '')
        audio.tags.add(TIT2(encoding=3, text=title))
        audio.tags.add(TPE1(encoding=3, text=artist))
        audio.tags.add(COMM(encoding=3, lang='eng', desc='', text=f'https://t.me/{clean_channel}'))

        if os.path.exists(cover_file):
            with Image.open(cover_file) as img:
                img = img.convert('RGB')
                img_byte_arr = io.BytesIO()
                img.save(img_byte_arr, format='JPEG', quality=95)
                img_data = img_byte_arr.getvalue()

            audio.tags.add(APIC(
                encoding=3,
                mime='image/jpeg',
                type=3,
                desc='Cover',
                data=img_data
            ))
        audio.save(v2_version=3)
    except Exception as e:
        log(f"Tag Error: {e}")


def create_demo_voice_ffmpeg(input_path, output_path, start_sec=40, duration_sec=40):
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(start_sec),
        "-t", str(duration_sec),
        "-i", input_path,
        "-vn",
        "-c:a", "libopus",
        "-b:a", "48k",
        "-ar", "48000",
        "-ac", "1",
        "-application", "voip",
        "-af", "afade=t=in:ss=0:d=1,afade=t=out:st=38:d=2",
        output_path
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return start_sec


async def scan_photos_cycle():
    while True:
        try:
            await ensure_connection()
            if len(PHOTO_QUEUE) < 6:
                sources = list(SOURCE_PHOTO_CHANNELS)
                random.shuffle(sources)

                for ch in sources:
                    if len(PHOTO_QUEUE) >= 6:
                        break
                    try:
                        count = 0
                        async for msg in user_client.iter_messages(ch, limit=300):
                            count += 1
                            if count % 30 == 0:
                                await asyncio.sleep(0.05)

                            photo_obj = None
                            if msg.photo:
                                photo_obj = msg.photo
                            elif msg.media and hasattr(msg.media, 'photo') and msg.media.photo:
                                photo_obj = msg.media.photo

                            if not photo_obj:
                                continue

                            caption = (msg.text or "").strip()
                            check_text = caption
                            if ch.lower() == 'playvibes':
                                check_text = re.sub(r'https?://(?:t\.me|telegram\.me)/(?:c/)?PLAYVIBES(?:/\d+)?', '', check_text, flags=re.IGNORECASE)
                                check_text = re.sub(r't\.me/PLAYVIBES(?:/\d+)?', '', check_text, flags=re.IGNORECASE)
                                check_text = re.sub(r'@PLAYVIBES', '', check_text, flags=re.IGNORECASE)

                            if re.search(r'(https?://|t\.me/|joinchat)', check_text, re.IGNORECASE):
                                continue

                            photo_id_key = f"photo_id_{photo_obj.id}"
                            photo_msg_key = f"photo_{msg.chat_id}_{msg.id}"

                            if photo_id_key in SEEN_PHOTOS or photo_msg_key in SEEN_PHOTOS:
                                continue

                            save_seen_photo(photo_id_key)
                            save_seen_photo(photo_msg_key)

                            PHOTO_QUEUE.append({
                                'chat': ch,
                                'id': msg.id,
                                'key': photo_id_key
                            })
                            log(f"Photo Queued from {ch} (Total: {len(PHOTO_QUEUE)})")

                            if len(PHOTO_QUEUE) >= 6:
                                break
                    except Exception as err:
                        log(f"Photo Channel Error on {ch}: {err}")
        except Exception as e:
            log(f"Photo Cycle Error: {e}")

        await asyncio.sleep(60)


def _is_duplicate_track(raw_title, clean_title, clean_title_lower, track_key, doc_key, canon_key, batch_seen, batch_canon_seen):
    if (
        doc_key in SEEN_TRACKS
        or track_key in SEEN_TRACKS
        or clean_title_lower in SEEN_TRACKS
        or doc_key in batch_seen
        or track_key in batch_seen
        or clean_title_lower in batch_seen
        or (canon_key and canon_key in batch_canon_seen)
        or is_similar_to_seen_track(raw_title, clean_title)
    ):
        return True
    for seen in list(SEEN_TRACKS):
        if len(seen) > 4 and not seen.startswith("doc_") and (seen in clean_title_lower or clean_title_lower in seen):
            return True
    return False


async def scan_music_cycle():
    """اسکن اولویت‌دار منابع با تنوع کانالی و عقب‌گرد خودکار به پست‌های قدیمی‌تر در صورت نبودِ ترک جدید."""
    while True:
        try:
            await ensure_connection()
            if len(MUSIC_QUEUE) < 10:
                priority_channels = list(SOURCE_MUSIC_CHANNELS)
                if FOREIGN_MUSIC_CHANNEL not in priority_channels:
                    priority_channels.append(FOREIGN_MUSIC_CHANNEL)

                batch_seen = set()
                batch_canon_seen = set()
                per_channel_picks = {}

                for depth_limit in (20, 80, 250):
                    for priority_idx, ch in enumerate(priority_channels):
                        if len(per_channel_picks.get(ch, [])) >= 2:
                            continue
                        try:
                            async for msg in user_client.iter_messages(ch, limit=depth_limit):
                                if not msg.audio:
                                    continue

                                duration = 0
                                raw_title = ""
                                raw_performer = ""
                                for attr in msg.audio.attributes:
                                    if isinstance(attr, DocumentAttributeAudio):
                                        duration = attr.duration or 0
                                        raw_title = attr.title or ""
                                        raw_performer = attr.performer or ""

                                if duration < 100 or duration > 600:
                                    continue

                                if any(w in raw_title.lower() for w in ['demo', 'دمو', 'preview']):
                                    continue

                                clean_title = clean_track_name(raw_title)
                                clean_title_lower = clean_title.lower()
                                canon_key = canonicalize_track_key(clean_title)
                                track_key = f"{clean_title_lower}_{duration}"
                                doc_key = f"doc_{msg.audio.id}"

                                if _is_duplicate_track(
                                    raw_title, clean_title, clean_title_lower,
                                    track_key, doc_key, canon_key, batch_seen, batch_canon_seen
                                ):
                                    continue

                                batch_seen.update((doc_key, track_key, clean_title_lower))
                                if canon_key:
                                    batch_canon_seen.add(canon_key)

                                is_foreign = (ch == FOREIGN_MUSIC_CHANNEL)
                                per_channel_picks.setdefault(ch, []).append({
                                    'chat': ch,
                                    'id': msg.id,
                                    'is_foreign': is_foreign,
                                    'priority': priority_idx,
                                    'depth': depth_limit,
                                    'date': msg.date,
                                    'key': track_key,
                                    'clean_title': clean_title_lower,
                                    'canon_key': canon_key,
                                    'doc_key': doc_key,
                                    'title': raw_title,
                                    'performer': raw_performer,
                                    'duration': duration,
                                    'channel': ch
                                })

                                if len(per_channel_picks[ch]) >= 2:
                                    break
                        except Exception as ch_err:
                            log(f"Music Scan Channel Error on {ch} (limit={depth_limit}): {ch_err}")

                    total_found = sum(len(v) for v in per_channel_picks.values())
                    if total_found >= 10:
                        break

                ordered_candidates = []
                for r in range(2):
                    for ch in priority_channels:
                        picks = per_channel_picks.get(ch) or []
                        if r < len(picks):
                            ordered_candidates.append(picks[r])

                for item in ordered_candidates:
                    if len(MUSIC_QUEUE) >= 12:
                        break
                    if is_similar_to_seen_track(item['title'], item['clean_title']):
                        continue
                    save_seen_track(item['key'])
                    save_seen_track(item['clean_title'])
                    save_seen_track(item['doc_key'])
                    if item.get('canon_key'):
                        SEEN_CANONICAL_TRACKS.add(item['canon_key'])
                    MUSIC_QUEUE.append(item)
                    log(
                        f"Music Queued [P{item['priority']} depth={item['depth']}]: "
                        f"{item['title']} ({item['duration']}s) from {item['channel']} (Total: {len(MUSIC_QUEUE)})"
                    )

        except Exception as e:
            log(f"Music Cycle Error: {e}")

        await asyncio.sleep(60)


async def broadcast_package(include_photo: bool, label: str) -> bool:
    log(f"--- Triggering broadcast for {label} (Photo: {include_photo}) ---")
    await ensure_connection()

    retry_wait = 0
    while (len(MUSIC_QUEUE) < 2 or (include_photo and len(PHOTO_QUEUE) < 1)) and retry_wait < 12:
        await asyncio.sleep(5 if TEST_MODE else 10)
        retry_wait += 1

    if len(MUSIC_QUEUE) < 2:
        log("Not enough music in queue yet.")
        return False

    clean_target = TARGET_CHANNEL.replace('@', '').replace('https://t.me/', '')
    channel_link = f"https://t.me/{clean_target}"

    temp_photo = None
    photo_caption = ""
    if include_photo and len(PHOTO_QUEUE) >= 1:
        p_item = PHOTO_QUEUE.pop(0)
        try:
            fresh_photo_msg = await user_client.get_messages(p_item['chat'], ids=p_item['id'])
            if fresh_photo_msg and fresh_photo_msg.media:
                temp_photo = f"photo_{p_item['id']}.jpg"
                await user_client.download_media(fresh_photo_msg, file=temp_photo)
                photo_caption = f'<blockquote><a href="{channel_link}"><b>🆔 @{clean_target}</b></a></blockquote>'
        except Exception as pe:
            log(f"Photo Fresh Download Error: {pe}")

    prepared_tracks = []
    for idx in range(2):
        if not MUSIC_QUEUE:
            break
        m_item = MUSIC_QUEUE.pop(0)
        try:
            fresh_music_msg = await user_client.get_messages(m_item['chat'], ids=m_item['id'])
            if not fresh_music_msg or not fresh_music_msg.audio:
                continue

            raw_title = m_item.get('title') or "New Remix"
            raw_performer = m_item.get('performer') or ""
            duration = m_item.get('duration') or 0

            track_name = clean_track_name(raw_title)
            display_title = f"{track_name} - @{clean_target}"
            display_performer = get_clean_artist_or_channel_label(raw_performer, clean_target)

            temp_full = f"full_{fresh_music_msg.id}.mp3"
            temp_demo = f"demo_{fresh_music_msg.id}.ogg"

            await user_client.download_media(fresh_music_msg, file=temp_full)
            update_metadata_and_cover(temp_full, display_title, display_performer, COVER_PATH)

            # بخش دمو دقیقاً بدون تغییر
            start_sec = create_demo_voice_ffmpeg(temp_full, temp_demo, start_sec=40, duration_sec=40)

            ai_desc = await generate_ai_music_description(
                audio_file_path=temp_demo if os.path.exists(temp_demo) else temp_full,
                track_name=track_name,
                artist_name=display_performer,
            )

            proxy_link = await get_latest_proxy()
            m, s = divmod(start_sec, 60)
            timestamp_str = f"{m:02d}:{s:02d}"

            caption_demo = (
                f"<b>name: {track_name}</b>\n"
                f"<b>Demo⚠️⏯️</b>\n\n"
                f'<blockquote><a href="{channel_link}"><b>🆔 @{clean_target}</b></a></blockquote>\n\n'
                f"<b>🛑O.file👇</b>"
            )

            caption_full = (
                f"<b>name: {track_name}</b>\n"
                f"<b>full music ✅️⏯️</b>\n"
                f'<a href="{proxy_link}"><b>proxy</b></a>\n\n'
                f"<b>🎧 پارت دمو (لمس کنید) ⇦ {timestamp_str}</b>\n\n"
                f"<blockquote><b>{ai_desc}</b></blockquote>\n"
                f'<blockquote><a href="{channel_link}"><b>🎷&nbsp;&nbsp;معرفی بهترین ریمیکسها&nbsp;&nbsp;🎼</b></a></blockquote>\n'
                f"<blockquote><b>🆔 @{clean_target}</b></blockquote>"
            )

            prepared_tracks.append({
                "temp_demo": temp_demo,
                "caption_demo": caption_demo,
                "temp_full": temp_full,
                "caption_full": caption_full,
                "duration": duration,
                "display_title": display_title,
                "display_performer": display_performer
            })
        except Exception as m_err:
            log(f"Music Fresh Download Error for {m_item.get('title')}: {m_err}")

    if not prepared_tracks:
        return False

    try:
        log(f"Broadcasting package to {TARGET_CHANNEL}...")

        if temp_photo and os.path.exists(temp_photo):
            uploaded_photo = await bot_client.upload_file(temp_photo)
            target_peer = await bot_client.get_input_entity(TARGET_CHANNEL)
            caption_text, entities = await bot_client._parse_message_text(photo_caption, 'html')

            await bot_client(SendMediaRequest(
                peer=target_peer,
                media=InputMediaUploadedPhoto(file=uploaded_photo, spoiler=True),
                message=caption_text,
                entities=entities,
                silent=True
            ))

        for t in prepared_tracks:
            await bot_client.send_file(
                TARGET_CHANNEL,
                t["temp_demo"],
                caption=t["caption_demo"],
                parse_mode='html',
                voice_note=True,
                silent=True
            )

            await bot_client.send_file(
                TARGET_CHANNEL,
                t["temp_full"],
                caption=t["caption_full"],
                parse_mode='html',
                silent=True,
                thumb=COVER_PATH if os.path.exists(COVER_PATH) else None,
                attributes=[DocumentAttributeAudio(duration=t["duration"], title=t["display_title"], performer=t["display_performer"])]
            )

        log(f"Broadcast successful for {label}!")
        return True
    finally:
        if temp_photo and os.path.exists(temp_photo):
            try: os.remove(temp_photo)
            except Exception: pass
        for t in prepared_tracks:
            if os.path.exists(t.get("temp_demo", "")):
                try: os.remove(t["temp_demo"])
                except Exception: pass
            if os.path.exists(t.get("temp_full", "")):
                try: os.remove(t["temp_full"])
                except Exception: pass


async def publisher_worker():
    if TEST_MODE:
        log("TEST_MODE active: waiting for queues to fill, then sending 1 immediate test batch...")
        test_sent = False
        while not test_sent:
            try:
                if len(MUSIC_QUEUE) >= 2 and len(PHOTO_QUEUE) >= 1:
                    test_sent = await broadcast_package(include_photo=True, label="IMMEDIATE_TEST")
                    if test_sent:
                        log("TEST_MODE completed! Check @xibopay. Set TEST_MODE=false to switch to @remixiyu.")
                        break
            except Exception as e:
                log(f"Test Publisher Error: {e}")
            await asyncio.sleep(5)
        while True:
            await asyncio.sleep(3600)

    last_processed_slot = get_last_processed_slot()

    while True:
        try:
            now = datetime.now(IRAN_TZ)
            current_hour = now.hour
            current_minute = now.minute

            matched_slot = None
            include_photo = False

            for (sh, sm), has_photo in SCHEDULE_CONFIG.items():
                if current_hour == sh and sm <= current_minute <= sm + 5:
                    matched_slot = (sh, sm)
                    include_photo = has_photo
                    break

            if matched_slot is not None:
                sh, sm = matched_slot
                slot_key = f"{now.strftime('%Y-%m-%d')}_{sh:02d}_{sm:02d}"

                if last_processed_slot != slot_key:
                    success = await broadcast_package(include_photo=include_photo, label=f"{sh:02d}:{sm:02d}")
                    if success:
                        last_processed_slot = slot_key
                        set_last_processed_slot(slot_key)

        except Exception as e:
            log(f"Publisher Worker Error: {e}")

        await asyncio.sleep(20)


async def handle_ping(request):
    return web.Response(text="OK")


async def run_server():
    app = web.Application()
    app.router.add_get('/', handle_ping)
    app.router.add_get('/health', handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 8080))
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    log(f"Keep-Alive Server listening on port {port}...")


async def main():
    await run_server()

    log("Connecting user client...")
    await user_client.start()

    if not await user_client.is_user_authorized():
        log("Auth Error: STRING_SESSION is unauthorized!")
        return

    me = await user_client.get_me()
    log(f"User Client connected successfully as @{me.username or me.id}!")

    log("Connecting channel bot...")
    await bot_client.start(bot_token=BOT_TOKEN)
    bot_info = await bot_client.get_me()
    log(f"Bot Client connected successfully as @{bot_info.username}!")

    await load_history_from_target()

    await asyncio.gather(
        scan_photos_cycle(),
        scan_music_cycle(),
        publisher_worker()
    )


if __name__ == '__main__':
    asyncio.run(main())
