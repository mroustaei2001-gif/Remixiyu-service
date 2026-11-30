import asyncio
import html
import os
import re
import sys
import tempfile
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.tl.types import DocumentAttributeAudio, DocumentAttributeFilename
from reel_maker import (
    COVER_FALLBACK_PATH,
    build_black_eq_video,
    build_synced_reel,
    cut_audio_segment,
    prepare_channel_music_package,
)

raw_api_id = os.environ.get("TG_API_ID") or os.environ.get("API_ID") or "0"
API_ID = int(str(raw_api_id).strip() or "0")
API_HASH = (os.environ.get("TG_API_HASH") or os.environ.get("API_HASH") or "").strip()
BOT_TOKEN = (os.environ.get("REEL_BOT_TOKEN") or os.environ.get("BOT_TOKEN") or "").strip()

# آیدی یا یوزرنیم کانال مقصد برای دستور .post (مثال: @remixiyu یا -1001234567890)
RAW_TARGET_CHANNEL = (os.environ.get("TARGET_CHANNEL") or "@remixiyu").strip()
TARGET_CHANNEL = int(RAW_TARGET_CHANNEL) if re.fullmatch(r"-?\d+", RAW_TARGET_CHANNEL) else RAW_TARGET_CHANNEL

# اختیاری: آیدی عددی ادمین‌ها با ویرگول (مثلاً "12345678,87654321") تا فقط خودتان بتوانید در کانال پست بگذارید
RAW_ADMIN_IDS = (os.environ.get("ADMIN_IDS") or "").strip()
ADMIN_IDS = {int(x.strip()) for x in RAW_ADMIN_IDS.split(",") if x.strip().lstrip("-").isdigit()}

# اختیاری: لینک پروکسی جهت درج در کپشن فایل کامل
PROXY_LINK = (os.environ.get("PROXY_LINK") or "").strip()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSION_PATH = os.path.join(BASE_DIR, "reel_bot_session")
BG_VIDEO_PATH = os.path.join(BASE_DIR, "bg.mp4")

client = TelegramClient(SESSION_PATH, API_ID, API_HASH)


def _log(msg: str):
    print(f"[REEL_BOT] {msg}", file=sys.stderr, flush=True)


def _is_admin(event) -> bool:
    if not ADMIN_IDS:
        return True
    return event.sender_id in ADMIN_IDS


def _is_audio_or_voice(msg) -> bool:
    if not msg:
        return False
    if msg.audio or msg.voice:
        return True
    if msg.document and msg.document.mime_type:
        return msg.document.mime_type.startswith("audio/")
    return False


def _is_video_or_photo(msg) -> bool:
    if not msg:
        return False
    if msg.video or msg.photo:
        return True
    if msg.document and msg.document.mime_type:
        return msg.document.mime_type.startswith(("video/", "image/"))
    return False


def _is_photo(msg) -> bool:
    if not msg:
        return False
    if msg.photo:
        return True
    if msg.document and msg.document.mime_type:
        return msg.document.mime_type.startswith("image/")
    return False


def _extract_tg_audio_meta(msg) -> tuple[str, str]:
    """عنوان و خواننده ثبت‌شده در متادیتای پیام تلگرام را می‌خواند."""
    title = ""
    artist = ""
    filename = ""
    if msg and msg.document:
        for attr in msg.document.attributes:
            if isinstance(attr, DocumentAttributeAudio):
                title = attr.title or title
                artist = attr.performer or artist
            elif isinstance(attr, DocumentAttributeFilename):
                filename = attr.file_name or filename
    return title or filename, artist


def _parse_post_args(raw_text: str) -> tuple[str | None, str | None, str | None, str]:
    """
    پشتیبانی از دو فرمت ورودی برای .post و .preview:
    1) تک‌خطی با جداکننده | :
       .post 00:40 | نام آهنگ | نام خواننده | متن کپشن
    2) ساده بدون | :
       .post
       .post 00:40
       .post 00:40 متن کپشن دلخواه
    """
    raw = (raw_text or "").strip()
    if not raw:
        return None, None, None, ""

    time_re = re.compile(r"^\d{1,2}:\d{2}$|^\d+$")

    if "|" in raw:
        parts = [p.strip() for p in raw.split("|")]
        demo_start = None
        if parts and time_re.match(parts[0]):
            demo_start = parts.pop(0)
        custom_title = parts[0] if len(parts) >= 1 and parts[0] else None
        custom_artist = parts[1] if len(parts) >= 2 and parts[1] else None
        custom_caption = parts[2] if len(parts) >= 3 and parts[2] else ""
        return demo_start, custom_title, custom_artist, custom_caption

    tokens = raw.split(None, 1)
    if time_re.match(tokens[0]):
        demo_start = tokens[0]
        custom_caption = tokens[1].strip() if len(tokens) > 1 else ""
        return demo_start, None, None, custom_caption

    return None, None, None, raw


def _build_channel_captions(title: str, artist: str, custom_caption: str = "") -> tuple[str, str]:
    safe_title = html.escape(title)
    safe_artist = html.escape(artist)
    safe_custom = html.escape(custom_caption.strip()) if custom_caption else ""

    custom_block = f"\n\n{safe_custom}" if safe_custom else ""
    proxy_block = f'\n🔗 <a href="{html.escape(PROXY_LINK)}">پروکسی رایگان</a>' if PROXY_LINK else ""

    demo_caption = (
        f"🎧 <b>{safe_title}</b>\n"
        f"🎙 <i>{safe_artist}</i>"
        f"{custom_block}\n\n"
        f"🔊 <b>دمو (۴۰ ثانیه)</b>\n"
        f'🌐 <a href="https://t.me/remixiyu">@remixiyu</a>'
    )

    full_caption = (
        f"🎵 <b>{safe_title}</b>\n"
        f"👤 {safe_artist}"
        f"{custom_block}"
        f"{proxy_block}\n\n"
        f'🆔 <a href="https://t.me/remixiyu">@remixiyu</a>\n'
        f'📸 <a href="https://instagram.com/remixiyu">Instagram</a>'
    )

    return demo_caption, full_caption


@client.on(events.NewMessage(pattern=r"^/start(?:\s|$)"))
async def handle_start(event):
    await event.reply(
        "ربات آماده است:\n\n"
        "1️⃣ **برش موزیک (تا ۶۰ ثانیه):**\n"
        "روی موزیک ریپلای کنید: `.cut 00:00 01:00`\n\n"
        "2️⃣ **ثبت بک‌گراند ریلز (ویدئو یا عکس خام):**\n"
        "روی ویدئو/عکس ریپلای کنید: `.setbg`\n\n"
        "3️⃣ **ساخت ریلز کامل با اکولایزر:**\n"
        "روی موزیک ریپلای کنید: `.reel 00:00 01:00`\n\n"
        "4️⃣ **اکولایزر مشکی HD برای کپ‌کات:**\n"
        "• روی موزیک: `.eq` یا `.eq 00:30 01:30`\n\n"
        "5️⃣ **ادیت کامل موزیک + دمو و ارسال در کانال:**\n"
        "• ثبت کاور ثابت کانال: ریپلای روی عکس با `.setcover`\n"
        "• پیش‌نمایش در چت خودتان: ریپلای روی موزیک با `.preview`\n"
        "• انتشار مستقیم در کانال: ریپلای روی موزیک با `.post`\n"
        "• با تنظیم دستی شروع دمو و مشخصات:\n"
        "`.post 00:40 | نام آهنگ | خواننده | متن کپشن`"
    )


@client.on(events.NewMessage(pattern=r"^\.setbg(?:\s|$)"))
async def handle_setbg(event):
    reply = await event.get_reply_message()
    if not _is_video_or_photo(reply):
        await event.reply("❌ ابتدا یک ویدئو یا عکس بفرستید و روی آن `.setbg` بزنید.")
        return

    status = await event.reply("⏳ در حال ذخیره بک‌گراند ریلز...")
    if os.path.exists(BG_VIDEO_PATH):
        os.remove(BG_VIDEO_PATH)

    downloaded = await reply.download_media(file=BG_VIDEO_PATH)
    if (
        downloaded
        and os.path.exists(downloaded)
        and os.path.abspath(downloaded) != os.path.abspath(BG_VIDEO_PATH)
    ):
        os.replace(downloaded, BG_VIDEO_PATH)

    if not os.path.exists(BG_VIDEO_PATH) or os.path.getsize(BG_VIDEO_PATH) == 0:
        await status.edit("❌ ذخیره بک‌گراند ناموفق بود.")
        return

    _log(f"بک‌گراند ذخیره شد: {BG_VIDEO_PATH} ({os.path.getsize(BG_VIDEO_PATH)} bytes)")
    await status.edit("✅ بک‌گراند ریلز ذخیره شد.")


@client.on(events.NewMessage(pattern=r"^\.setcover(?:\s|$)"))
async def handle_setcover(event):
    if not _is_admin(event):
        return
    reply = await event.get_reply_message()
    if not _is_photo(reply):
        await event.reply("❌ روی یک عکس ریپلای کنید و `.setcover` بفرستید.")
        return

    status = await event.reply("⏳ در حال ذخیره کاور ثابت موزیک‌های کانال...")
    if os.path.exists(COVER_FALLBACK_PATH):
        os.remove(COVER_FALLBACK_PATH)

    downloaded = await reply.download_media(file=COVER_FALLBACK_PATH)
    if (
        downloaded
        and os.path.exists(downloaded)
        and os.path.abspath(downloaded) != os.path.abspath(COVER_FALLBACK_PATH)
    ):
        os.replace(downloaded, COVER_FALLBACK_PATH)

    if not os.path.exists(COVER_FALLBACK_PATH) or os.path.getsize(COVER_FALLBACK_PATH) == 0:
        await status.edit("❌ ذخیره کاور ناموفق بود.")
        return

    await status.edit("✅ کاور ثابت موزیک‌های کانال ذخیره شد (`cover.png`).")


@client.on(events.NewMessage(pattern=r"^\.cut(?:\s+(.+))?$"))
async def handle_cut(event):
    reply = await event.get_reply_message()
    if not _is_audio_or_voice(reply):
        await event.reply("❌ روی یک فایل موزیک ریپلای کنید و بنویسید: `.cut 00:00 01:00`")
        return

    args = (event.pattern_match.group(1) or "").strip().split()
    if len(args) < 2:
        await event.reply("❌ فرمت صحیح: `.cut زمان_شروع زمان_پایان` (مثال: `.cut 00:00 01:00`)")
        return

    start_str, end_str = args[0], args[1]
    status = await event.reply("✂️ در حال برش موزیک...")

    with tempfile.TemporaryDirectory() as tmpdir:
        src_audio = os.path.join(tmpdir, "source_audio")
        out_audio = os.path.join(tmpdir, "cut_segment.mp3")

        downloaded = await reply.download_media(file=src_audio)
        if not downloaded or not os.path.exists(downloaded):
            await status.edit("❌ دانلود فایل موزیک انجام نشد.")
            return

        ok, dur, msg = cut_audio_segment(downloaded, out_audio, start_str, end_str)
        if not ok:
            await status.edit(f"❌ {msg}")
            return

        await event.respond(file=out_audio, message=f"🎵 {msg}")
        await status.delete()


@client.on(events.NewMessage(pattern=r"^\.reel(?:\s+([\s\S]+))?$", func=lambda e: bool(e.text)))
async def handle_reel(event):
    reply = await event.get_reply_message()
    if not _is_audio_or_voice(reply):
        await event.reply("❌ روی فایل موزیک ریپلای کنید و بنویسید: `.reel 00:00 01:00`")
        return

    if not os.path.exists(BG_VIDEO_PATH) or os.path.getsize(BG_VIDEO_PATH) == 0:
        await event.reply("❌ ابتدا یک ویدئو یا عکس خام بدون واترماک بفرستید و با `.setbg` ثبت کنید.")
        return

    raw_arg = (event.pattern_match.group(1) or "").strip()
    time_tokens = raw_arg.split()
    if len(time_tokens) < 2:
        await event.reply("❌ زمان شروع و پایان را وارد کنید؛ مثال: `.reel 00:00 01:00`")
        return

    start_str, end_str = time_tokens[0], time_tokens[1]
    status = await event.reply("🎬 در حال ساخت ریلز با اکولایزر...")
    _log(f"درخواست ساخت ریلز دریافت شد: {start_str} تا {end_str}")

    with tempfile.TemporaryDirectory() as tmpdir:
        src_audio = os.path.join(tmpdir, "track_audio")
        out_video = os.path.join(tmpdir, "final_reel.mp4")

        downloaded = await reply.download_media(file=src_audio)
        if not downloaded or not os.path.exists(downloaded):
            await status.edit("❌ دانلود موزیک ناموفق بود.")
            return

        loop = asyncio.get_running_loop()
        ok, info_msg = await loop.run_in_executor(
            None,
            lambda: build_synced_reel(
                video_path=BG_VIDEO_PATH,
                audio_path=downloaded,
                output_path=out_video,
                start_str=start_str,
                end_str=end_str,
                lyrics_text="",
            ),
        )
        if not ok:
            await status.edit(f"❌ {info_msg}")
            return

        await event.respond(file=out_video, message=f"✅ {info_msg}")
        await status.delete()


@client.on(events.NewMessage(pattern=r"^\.eq(?:\s+([\s\S]+))?$", func=lambda e: bool(e.text)))
async def handle_eq(event):
    reply = await event.get_reply_message()
    if not _is_audio_or_voice(reply):
        await event.reply(
            "❌ روی یک فایل موزیک ریپلای کنید و یکی از دستورهای زیر را بفرستید:\n"
            "• `.eq` (کل موزیک تا ۶۰ ثانیه)\n"
            "• `.eq 00:30 01:30` (بازه مشخص)"
        )
        return

    raw_arg = (event.pattern_match.group(1) or "").strip()
    tokens = raw_arg.split()

    use_random_palette = False
    time_tokens = []
    for tok in tokens:
        if tok.lower() in ("color", "random", "رنگ", "رنگی"):
            use_random_palette = True
        else:
            time_tokens.append(tok)

    start_str = time_tokens[0] if len(time_tokens) >= 1 else None
    end_str = time_tokens[1] if len(time_tokens) >= 2 else None

    status = await event.reply("🎛 در حال ساخت اکولایزر مشکی HD (30fps)...")
    _log(f"درخواست اکولایزر مشکی دریافت شد: start={start_str}, end={end_str}, color={use_random_palette}")

    with tempfile.TemporaryDirectory() as tmpdir:
        src_audio = os.path.join(tmpdir, "eq_audio")
        out_video = os.path.join(tmpdir, "eq_black_hd.mp4")

        downloaded = await reply.download_media(file=src_audio)
        if not downloaded or not os.path.exists(downloaded):
            await status.edit("❌ دانلود موزیک ناموفق بود.")
            return

        loop = asyncio.get_running_loop()
        try:
            ok, info_msg = await loop.run_in_executor(
                None,
                lambda: build_black_eq_video(
                    audio_path=downloaded,
                    output_path=out_video,
                    start_str=start_str,
                    end_str=end_str,
                    use_random_palette=use_random_palette,
                ),
            )
        except ValueError as ve:
            await status.edit(f"❌ {ve}")
            return
        except Exception as e:
            await status.edit(f"❌ خطا در پردازش اکولایزر: {str(e)[:250]}")
            return

        if not ok:
            await status.edit(f"❌ {info_msg}")
            return

        await event.respond(
            file=out_video,
            supports_streaming=True,
            message=f"✅ {info_msg}\n💡 در کپ‌کات: `Add overlay` ← `Splice` ← `Lighten`",
        )
        await status.delete()


@client.on(events.NewMessage(pattern=r"^\.(post|preview)(?:\s+([\s\S]+))?$", func=lambda e: bool(e.text)))
async def handle_channel_post(event):
    cmd_name = event.pattern_match.group(1).lower()
    if cmd_name == "post" and not _is_admin(event):
        await event.reply("❌ دسترسی ارسال مستقیم به کانال فقط برای ادمین مجاز است.")
        return

    reply = await event.get_reply_message()
    if not _is_audio_or_voice(reply):
        await event.reply(
            "❌ روی فایل موزیک ریپلای کنید و دستور را بفرستید:\n"
            "• ساده: `.post` یا `.preview`\n"
            "• با زمان شروع دمو: `.post 00:40`\n"
            "• کامل: `.post 00:40 | نام آهنگ | خواننده | متن کپشن`"
        )
        return

    raw_arg = event.pattern_match.group(2) or ""
    demo_start, custom_title, custom_artist, custom_caption = _parse_post_args(raw_arg)
    fb_title, fb_artist = _extract_tg_audio_meta(reply)

    target_chat = TARGET_CHANNEL if cmd_name == "post" else event.chat_id
    action_label = f"کانال ({TARGET_CHANNEL})" if cmd_name == "post" else "پیش‌نمایش"
    status = await event.reply(f"🎧 در حال ادیت متادیتا، کاور و ساخت دمو برای {action_label}...")

    with tempfile.TemporaryDirectory() as tmpdir:
        src_audio = os.path.join(tmpdir, "raw_track")
        downloaded = await reply.download_media(file=src_audio)
        if not downloaded or not os.path.exists(downloaded):
            await status.edit("❌ دانلود فایل موزیک ناموفق بود.")
            return

        loop = asyncio.get_running_loop()
        try:
            ok, result = await loop.run_in_executor(
                None,
                lambda: prepare_channel_music_package(
                    audio_path=downloaded,
                    workdir=tmpdir,
                    demo_start_str=demo_start,
                    custom_title=custom_title,
                    custom_artist=custom_artist,
                    fallback_title=fb_title,
                    fallback_artist=fb_artist,
                ),
            )
        except ValueError as ve:
            await status.edit(f"❌ {ve}")
            return
        except Exception as e:
            await status.edit(f"❌ خطا در آماده‌سازی موزیک: {str(e)[:250]}")
            return

        if not ok:
            await status.edit(f"❌ {result}")
            return

        demo_caption, full_caption = _build_channel_captions(
            title=result["title"],
            artist=result["artist"],
            custom_caption=custom_caption,
        )

        try:
            # ۱. ارسال دموی ۴۰ ثانیه‌ای ویس
            await client.send_file(
                target_chat,
                file=result["demo_path"],
                caption=demo_caption,
                voice_note=True,
                parse_mode="html",
                attributes=[
                    DocumentAttributeAudio(
                        duration=result["demo_duration"],
                        voice=True,
                    )
                ],
            )

            # ۲. ارسال فایل کامل MP3 با کاور و تگ‌های اختصاصی کانال
            await client.send_file(
                target_chat,
                file=result["full_path"],
                caption=full_caption,
                thumb=result["thumb_path"],
                parse_mode="html",
                attributes=[
                    DocumentAttributeAudio(
                        duration=result["duration"],
                        title=result["title"],
                        performer=result["artist"],
                    )
                ],
            )
        except Exception as e:
            await status.edit(
                f"❌ خطا در ارسال به {action_label}: {e}\n"
                "مطمئن شوید ربات در کانال ادمین با دسترسی ارسال پست است."
            )
            return

        if cmd_name == "post":
            await status.edit(
                f"✅ موزیک **{result['title']}** همراه با دموی {result['demo_duration']} ثانیه‌ای "
                f"(شروع از ثانیه {result['demo_start']}) در کانال `{TARGET_CHANNEL}` منتشر شد."
            )
        else:
            await status.delete()


async def start_bot_with_flood_retry():
    if not BOT_TOKEN:
        raise RuntimeError("REEL_BOT_TOKEN یا BOT_TOKEN تنظیم نشده است.")

    while True:
        try:
            await client.start(bot_token=BOT_TOKEN)
            _log("Reel bot is running...")
            return
        except FloodWaitError as e:
            wait_sec = int(getattr(e, "seconds", 60)) + 2
            _log(f"FloodWaitError هنگام استارت ربات؛ انتظار به مدت {wait_sec} ثانیه...")
            await asyncio.sleep(wait_sec)


async def main():
    await start_bot_with_flood_retry()
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
