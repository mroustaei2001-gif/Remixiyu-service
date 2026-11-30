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

RAW_TARGET_CHANNEL = (os.environ.get("TARGET_CHANNEL") or "@remixiyu").strip()
TARGET_CHANNEL = int(RAW_TARGET_CHANNEL) if re.fullmatch(r"-?\d+", RAW_TARGET_CHANNEL) else RAW_TARGET_CHANNEL

RAW_ADMIN_IDS = (os.environ.get("ADMIN_IDS") or "").strip()
ADMIN_IDS = {int(x.strip()) for x in RAW_ADMIN_IDS.split(",") if x.strip().lstrip("-").isdigit()}

PROXY_LINK = (os.environ.get("PROXY_LINK") or "").strip()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSION_PATH = os.path.join(BASE_DIR, "reel_bot_session")
BG_VIDEO_PATH = os.path.join(BASE_DIR, "bg.mp4")

client = TelegramClient(SESSION_PATH, API_ID, API_HASH)

# حافظه موقت برای اتصال دمو و موزیک اصلی ساخته‌شده در .preview
# کلید: (chat_id, msg_id) -> مقدار: (demo_msg_id, full_msg_id)
PREVIEW_PAIR_CACHE: dict[tuple[int, int], tuple[int, int]] = {}
LAST_PREVIEW_BY_CHAT: dict[int, tuple[int, int]] = {}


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


def _parse_post_args(raw_text: str) -> tuple[str | None, str | None, str | None, str | None, str]:
    """
    پشتیبانی از تمام حالت‌های تنظیم دستی تایم دمو:
    • .preview 00:40
    • .preview 00:40 01:20
    • .preview 00:40 | نام آهنگ | خواننده | متن احساسی
    • .preview 00:40 01:20 | نام آهنگ | خواننده | متن احساسی
    """
    raw = (raw_text or "").strip()
    if not raw:
        return None, None, None, None, ""

    time_re = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$|^\d+$")

    if "|" in raw:
        parts = [p.strip() for p in raw.split("|")]
        demo_start = None
        demo_end = None
        first_tokens = parts[0].split()
        if first_tokens and time_re.match(first_tokens[0]):
            demo_start = first_tokens[0]
            if len(first_tokens) >= 2 and time_re.match(first_tokens[1]):
                demo_end = first_tokens[1]
            parts.pop(0)

        custom_title = parts[0] if len(parts) >= 1 and parts[0] else None
        custom_artist = parts[1] if len(parts) >= 2 and parts[1] else None
        custom_caption = parts[2] if len(parts) >= 3 and parts[2] else ""
        return demo_start, demo_end, custom_title, custom_artist, custom_caption

    tokens = raw.split()
    if time_re.match(tokens[0]):
        demo_start = tokens[0]
        if len(tokens) >= 2 and time_re.match(tokens[1]):
            demo_end = tokens[1]
            custom_caption = " ".join(tokens[2:]).strip()
            return demo_start, demo_end, None, None, custom_caption
        custom_caption = " ".join(tokens[1:]).strip()
        return demo_start, None, None, None, custom_caption

    return None, None, None, None, raw


def _build_channel_captions(
    title: str, demo_start_mmss: str, custom_caption: str = ""
) -> tuple[str, str]:
    safe_title = html.escape(title)
    sensory_line = html.escape(custom_caption.strip()) if custom_caption.strip() else "آرامشی که باید شنید 🎧"
    proxy_html = f'<a href="{html.escape(PROXY_LINK)}">proxy</a>' if PROXY_LINK else "proxy"

    demo_caption = (
        f"<b>name: {safe_title}\n"
        f"Demo⚠️⏯️</b>\n\n"
        f"<blockquote>🆔 @remixiyu</blockquote>\n\n"
        f"🛑<b>O.file👇</b>"
    )

    full_caption = (
        f"<b>name: {safe_title}\n"
        f"full music ✅⏯️\n"
        f"{proxy_html}</b>\n\n"
        f"🎧 <b>پارت دمو (لمس کنید) ⇐ {demo_start_mmss}</b>\n\n"
        f"<blockquote>{sensory_line}</blockquote>\n"
        f"<blockquote>🎷 معرفی بهترین ریمیکسها 🎼</blockquote>\n"
        f"<blockquote>🆔 @remixiyu</blockquote>"
    )

    return demo_caption, full_caption


@client.on(events.NewMessage(pattern=r"^/start(?:\s|$)"))
async def handle_start(event):
    await event.reply(
        "ربات آماده است:\n\n"
        "1️⃣ **برش موزیک:** `.cut 00:00 01:00`\n"
        "2️⃣ **ثبت بک‌گراند ریلز:** `.setbg`\n"
        "3️⃣ **ساخت ریلز کامل:** `.reel 00:00 01:00`\n"
        "4️⃣ **اکولایزر مشکی HD (بالانس ریتم+وکال):** `.eq 00:30 01:30`\n\n"
        "5️⃣ **ادیت و ارسال فوری موزیک به کانال:**\n"
        "• ثبت کاور کانال: `.setcover`\n"
        "• ساخت پیش‌نمایش با تایم دلخواه:\n"
        "  `.preview 00:40 01:20` یا `.preview 00:40`\n"
        "• پس از تایید، روی موزیک ادیت‌شده ریپلای کنید و فقط بنویسید **`.post`** "
        "(ابتدا دمو و سپس موزیک اصلی خودکار در کانال ارسال می‌شود)."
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
        await event.reply("❌ فرمت صحیح: `.cut زمان_شروع زمان_پایان`")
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
        await event.reply("❌ ابتدا یک ویدئو یا عکس خام بفرستید و با `.setbg` ثبت کنید.")
        return

    raw_arg = (event.pattern_match.group(1) or "").strip()
    time_tokens = raw_arg.split()
    if len(time_tokens) < 2:
        await event.reply("❌ زمان شروع و پایان را وارد کنید؛ مثال: `.reel 00:00 01:00`")
        return

    start_str, end_str = time_tokens[0], time_tokens[1]
    status = await event.reply("🎬 در حال ساخت ریلز با اکولایزر...")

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
        await event.reply("❌ روی یک فایل موزیک ریپلای کنید و `.eq` یا `.eq 00:30 01:30` بفرستید.")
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

    status = await event.reply("🎛 در حال ساخت اکولایزر مشکی (بالانس ریتم+وکال)...")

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
    raw_arg = (event.pattern_match.group(2) or "").strip()

    if cmd_name == "post" and not _is_admin(event):
        await event.reply("❌ دسترسی ارسال مستقیم به کانال فقط برای ادمین مجاز است.")
        return

    reply = await event.get_reply_message()

    # حالت سریع: اگر .post خالی روی موزیک ادیت‌شده (یا دموی ساخته‌شده در .preview) ریپلای شد
    # یا حتی بدون ریپلای ارسال شد، همان جفت دمو + موزیک اصلیِ آماده را پشت‌سرهم به کانال می‌فرستد
    if cmd_name == "post" and not raw_arg:
        pair = None
        if reply:
            pair = PREVIEW_PAIR_CACHE.get((event.chat_id, reply.id))
        else:
            pair = LAST_PREVIEW_BY_CHAT.get(event.chat_id)

        if pair:
            demo_msg_id, full_msg_id = pair
            status = await event.reply(f"🚀 در حال ارسال دمو و سپس موزیک اصلی به `{TARGET_CHANNEL}`...")
            try:
                msgs = await client.get_messages(event.chat_id, ids=[demo_msg_id, full_msg_id])
                demo_msg, full_msg = msgs[0], msgs[1]
                if not demo_msg or not full_msg:
                    await status.edit("❌ پیام‌های پیش‌نمایش پیدا نشدند؛ لطفاً دوباره `.preview` بگیرید.")
                    return

                # ۱. ارسال اول: دمو (بدون تگ فوروارد)
                await client.send_message(TARGET_CHANNEL, demo_msg)
                await asyncio.sleep(2)
                # ۲. ارسال دوم: موزیک اصلی (بدون تگ فوروارد)
                await client.send_message(TARGET_CHANNEL, full_msg)

                await status.edit(f"✅ دمو و سپس موزیک اصلی با موفقیت در کانال `{TARGET_CHANNEL}` منتشر شد.")
                return
            except Exception as e:
                await status.edit(
                    f"❌ خطا در ارسال به کانال: {e}\n"
                    "مطمئن شوید ربات در کانال ادمین با دسترسی Post Messages است."
                )
                return

    if not _is_audio_or_voice(reply):
        await event.reply(
            "❌ روی فایل موزیک ریپلای کنید:\n"
            "• ساخت پیش‌نمایش: `.preview 00:40 01:20` یا `.preview 00:40`\n"
            "• ارسال به کانال پس از تایید: روی موزیک ادیت‌شده ریپلای کنید و فقط `.post` بفرستید.\n"
            "• یا ارسال مستقیم: `.post 00:40 | نام آهنگ | خواننده | متن کوتاه`"
        )
        return

    demo_start, demo_end, custom_title, custom_artist, custom_caption = _parse_post_args(raw_arg)
    fb_title, fb_artist = _extract_tg_audio_meta(reply)

    target_chat = TARGET_CHANNEL if cmd_name == "post" else event.chat_id
    action_label = f"کانال ({TARGET_CHANNEL})" if cmd_name == "post" else "پیش‌نمایش"
    status = await event.reply(f"🎧 در حال ادیت موزیک و ساخت دمو برای {action_label}...")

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
                    demo_end_str=demo_end,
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
            demo_start_mmss=result["demo_start_mmss"],
            custom_caption=custom_caption,
        )

        try:
            # ۱. ارسال دموی ویس
            sent_demo = await client.send_file(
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

            # مکث ۲ ثانیه‌ای برای تضمین ترتیب دقیق در تلگرام
            await asyncio.sleep(2)

            # ۲. ارسال فایل کامل MP3 با کاور و فرمت Title - @remixiyu
            sent_full = await client.send_file(
                target_chat,
                file=result["full_path"],
                caption=full_caption,
                thumb=result["thumb_path"],
                parse_mode="html",
                attributes=[
                    DocumentAttributeAudio(
                        duration=result["duration"],
                        title=result["tagged_title"],
                        performer=result["artist"],
                    )
                ],
            )
        except Exception as e:
            await status.edit(
                f"❌ خطا در ارسال به {action_label}: {e}\n"
                "مطمئن شوید ربات در کانال ادمین با دسترسی Post Messages است."
            )
            return

        if cmd_name == "preview":
            pair = (sent_demo.id, sent_full.id)
            PREVIEW_PAIR_CACHE[(event.chat_id, sent_demo.id)] = pair
            PREVIEW_PAIR_CACHE[(event.chat_id, sent_full.id)] = pair
            LAST_PREVIEW_BY_CHAT[event.chat_id] = pair
            await status.edit("✅ پیش‌نمایش آماده شد؛ برای انتشار در کانال روی موزیک ریپلای کنید و `.post` بفرستید.")
        else:
            await status.edit(
                f"✅ موزیک **{result['title']}** (دمو از `{result['demo_start_mmss']}` به مدت {result['demo_duration']} ثانیه) "
                f"بلافاصله در کانال `{TARGET_CHANNEL}` منتشر شد."
            )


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
