import asyncio
import datetime
import functools
import logging
import os
import re
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import SimpleFilesPathWrapper, TelegramAPIServer
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

import cache_db
import config
import downloader
import fill
import random_source
from keyboards import quality_markup
from logger_setup import log_attempt, setup_logging

setup_logging()
logger = logging.getLogger(__name__)

# `pm2` bu faylni `python bot.py` orqali ishga tushiradi, shuning uchun bu modul
# "__main__" nomi ostida yuklanadi. panel.py va fill.py esa aylanma importdan qochish
# uchun funksiya ichida `import bot as bot_module` qiladi — nom "__main__"dan farqli
# ("bot") bo'lgani uchun Python uni sys.modules'da topolmay BUTUN FAYLNI IKKINCHI MARTA
# qaytadan bajaradi (yangi `router` va h.k. bilan), bu esa pastdagi
# `router.include_router(panel.router)` qatorida "Router is already attached"
# bilan yiqiladi — har safar panel admin tugmasi (random/kanal/admin qo'shish) yoki
# fill nomzod tanlashi shu yo'lni bossa. Joriy (to'liq yuklangan) modulni "bot" nomi
# bilan ham ro'yxatdan o'tkazib, qayta bajarilishning oldini olamiz.
sys.modules.setdefault("bot", sys.modules[__name__])

router = Router()

URL_RE = re.compile(r"https?://\S+")

QUALITY_LABELS = {"720p": "720p", "480p": "480p", "360p": "360p"}

# Juda qisqa videolar (masalan reklama/trailer parchalari) sifatsiz chiqishi ko'p
# kuzatilgan — _pick_random_candidate shulardan qochadi. DIQQAT (2026-12-08): dastlab
# 480 (8 daqiqa) edi, lekin manbadagi videolarning ~83%i shundan qisqa ekani aniqlandi —
# /random tez-tez "mos video topilmadi" bilan yiqilib qoldi. 120ga (2 daqiqa) tushirildi —
# faqat haqiqiy juda qisqa (teaser/reklama) klip rad etiladi.
MIN_DURATION_SEC = 120

# short id -> url (bitta so'rov davomida yashaydi, callback_data 64-bayt limiti uchun)
_url_registry: dict[str, str] = {}

download_queue: asyncio.Queue = asyncio.Queue()

# hajm tasdig'i so'rovi id -> admin javobini kutayotgan Future (bitta so'rov davomida yashaydi)
_pending_approvals: dict[str, asyncio.Future] = {}


# --- ruxsat/admin ------------------------------------------------------------------

def check_auth(user_id: int) -> bool:
    if not config.ALLOWED_USER_IDS:
        return True
    return user_id in config.ALLOWED_USER_IDS


def _persist_allowed_users() -> None:
    ids_line = ",".join(str(i) for i in config.ALLOWED_USER_IDS)
    if not os.path.exists(config.ENV_PATH):
        return
    with open(config.ENV_PATH, "r", encoding="utf-8") as f:
        lines = f.readlines()
    found = False
    for i, line in enumerate(lines):
        if line.startswith("ALLOWED_USER_IDS="):
            lines[i] = f"ALLOWED_USER_IDS={ids_line}\n"
            found = True
            break
    if not found:
        lines.append(f"ALLOWED_USER_IDS={ids_line}\n")
    with open(config.ENV_PATH, "w", encoding="utf-8") as f:
        f.writelines(lines)


def _add_admin_id(user_id: int) -> None:
    if user_id not in config.ALLOWED_USER_IDS:
        config.ALLOWED_USER_IDS.append(user_id)
        _persist_allowed_users()


def _do_addadmin(user_id: int) -> tuple[bool, str]:
    """`/addadmin` va panel '➕ Qo'shish' tugmasi uchun umumiy mantiq."""
    _add_admin_id(user_id)
    return True, f"✅ {user_id} admin qo'shildi."


def _do_removeadmin(user_id: int) -> tuple[bool, str]:
    """Panel '👥 Adminlar' ekranidagi [❌] tugmasi uchun — avval mavjud bo'lmagan buyruq."""
    if user_id in config.ALLOWED_USER_IDS:
        config.ALLOWED_USER_IDS.remove(user_id)
        _persist_allowed_users()
        return True, f"✅ {user_id} o'chirildi."
    return False, f"❌ {user_id} ro'yxatda topilmadi."


def _persist_channel_id(channel_id: str) -> None:
    """STORAGE_CHANNEL_ID, RANDOM_POST_CHAT_ID va FILL_CHANNEL_IDS'ni .env'ga yozib,
    joriy ishlayotgan jarayonning config qiymatlarini ham yangilaydi (restart shart
    emas). FILL_CHANNEL_IDS ham shu BITTA kanalga tenglashtiriladi — 2026-12-08,
    foydalanuvchi xabari bilan aniqlangan xato: avval FILL_CHANNEL_IDS bu yerdan
    mustaqil edi, panel orqali kanal almashtirilganda "to'ldirish" eski (endi
    uzilgan) kanalga postlashda davom etib qolardi."""
    if os.path.exists(config.ENV_PATH):
        with open(config.ENV_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()
        for key in ("STORAGE_CHANNEL_ID", "RANDOM_POST_CHAT_ID", "FILL_CHANNEL_IDS"):
            found = False
            for i, line in enumerate(lines):
                if line.startswith(f"{key}="):
                    lines[i] = f"{key}={channel_id}\n"
                    found = True
                    break
            if not found:
                lines.append(f"{key}={channel_id}\n")
        with open(config.ENV_PATH, "w", encoding="utf-8") as f:
            f.writelines(lines)
    config.STORAGE_CHANNEL_ID = channel_id
    config.RANDOM_POST_CHAT_ID = int(channel_id) if channel_id else config.ADMIN_ID
    config.FILL_CHANNEL_IDS = [int(channel_id)] if channel_id else []


# --- /start, /help -------------------------------------------------------------------

@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    if not check_auth(message.from_user.id):
        return
    if message.from_user.id == config.ADMIN_ID:
        import panel
        await panel.open_panel(message.bot, message.chat.id, message.from_user.id)
        return
    await message.answer(
        "🎬 Video-downloader botga xush kelibsiz!\n\n"
        "YouTube, Instagram, TikTok, Twitter/X, Facebook, Pinterest, Twitch clip va "
        "yt-dlp qo'llab-quvvatlaydigan boshqa saytlardan video yuklab olish uchun "
        "shunchaki havolani yuboring."
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    if not check_auth(message.from_user.id):
        return
    await message.answer(
        "📎 Havolani yuboring — sifat tanlash tugmalari chiqadi (360p / 720p / 480p).\n"
        "🎲 /random — saytdan tasodifiy video yuklab beradi.\n"
        "🔗 /setchannel <kanal_id> — kanalni ulash (faqat admin).\n"
        "🔌 /unsetchannel — kanalni uzish (faqat admin).\n"
        "🎛 /admin — tugmali boshqaruv paneli (faqat admin).\n"
        "⏳ Katta videolar bir necha daqiqa vaqt olishi mumkin, navbatda kutish ham bo'lishi mumkin.\n"
        f"📦 Maksimal fayl hajmi: {config.MAX_FILE_SIZE_MB}MB.\n"
        "🔴 Live-efirlar hozircha qo'llab-quvvatlanmaydi — faqat tugagach yuklab bo'ladi."
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if message.from_user.id != config.ADMIN_ID:
        return
    import panel
    await panel.open_panel(message.bot, message.chat.id, message.from_user.id)


@router.message(Command("addadmin"))
async def cmd_addadmin(message: Message) -> None:
    if not check_auth(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /addadmin <user_id>")
        return
    _, text = _do_addadmin(int(parts[1]))
    await message.answer(text)


# --- kanalni ulash/uzish ---------------------------------------------------------------

async def _do_setchannel(bot: Bot, channel_id: str) -> tuple[bool, str]:
    """`/setchannel` va panel '🔗 Ulash' oqimi uchun umumiy mantiq."""
    try:
        int(channel_id)
    except ValueError:
        return False, "❌ Kanal ID raqam bo'lishi kerak (masalan -1001234567890)."
    try:
        chat = await bot.get_chat(channel_id)
        member = await bot.get_chat_member(channel_id, bot.id)
        if member.status not in ("administrator", "creator"):
            return False, "❌ Bot shu kanalda admin emas. Avval botni admin qilib qo'shing."
    except Exception as e:
        return False, f"❌ Botga bu kanal ko'rinmayapti: {e}\nAvval botni kanalga admin qilib qo'shing."
    _persist_channel_id(channel_id)
    return True, (
        f"✅ Kanal ulandi: {chat.title} ({channel_id})\n"
        "Endi kesh va /random avtoposti shu kanalga yuboriladi."
    )


def _do_unsetchannel() -> tuple[bool, str]:
    """`/unsetchannel` va panel '🔌 Uzish' tugmasi uchun umumiy mantiq."""
    _persist_channel_id("")
    return True, (
        "✅ Kanal uzildi.\n"
        "Kesh o'chirilgan holatda ishlaydi (video to'g'ridan-to'g'ri foydalanuvchiga yuklanadi), "
        "/random avtoposti esa admin shaxsiy chatiga ketadi."
    )


@router.message(Command("setchannel"))
async def cmd_setchannel(message: Message) -> None:
    if message.from_user.id != config.ADMIN_ID:
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer(
            "Foydalanish: /setchannel <kanal_id>\n"
            "Masalan: /setchannel -1001234567890\n\n"
            "Avval botni shu kanalga ADMIN qilib qo'shing, keyin buyruqni yuboring."
        )
        return
    _, text = await _do_setchannel(message.bot, parts[1].strip())
    await message.answer(text)


@router.message(Command("unsetchannel"))
async def cmd_unsetchannel(message: Message) -> None:
    if message.from_user.id != config.ADMIN_ID:
        return
    _, text = _do_unsetchannel()
    await message.answer(text)


# --- tasodifiy video (saytning ro'yxat sahifalaridan) -----------------------------------

@router.message(Command("random"))
async def cmd_random(message: Message) -> None:
    if not check_auth(message.from_user.id):
        return
    await _send_random_video(message.bot, message.chat.id, label="🎲 Random video")


# /random hech qachon shu kategoriyalarga mos videoni yubormasin (foydalanuvchi so'ragan
# cheklov, 2026-08-10) — title/categories/tags/URL ichida shu kalit so'zlardan biri
# uchrasa nomzod butunlay rad etiladi (boshqa provayderdan/videodan qayta urinilaveradi).
_EXCLUDED_KEYWORDS_RE = re.compile(
    r"\b(gay|shemale|trans(?:gender|sexual)?|twink|femboy|crossdress(?:er)?|ladyboy|bareback)\b",
    re.IGNORECASE,
)


def _is_excluded_content(url: str, info: dict) -> bool:
    haystack_parts = [url, info.get("title") or ""]
    for key in ("categories", "tags"):
        value = info.get(key)
        if isinstance(value, (list, tuple)):
            haystack_parts.extend(str(v) for v in value)
    haystack = " ".join(haystack_parts)
    return bool(_EXCLUDED_KEYWORDS_RE.search(haystack))


async def _pick_random_candidate() -> tuple[str, dict] | None:
    """Provayderlardan (random_source._PROVIDERS, teng ehtimollik) ilgari yuborilmagan,
    live bo'lmagan, MAX_DURATION_SEC'dan uzun bo'lmagan va man etilgan kategoriyaga
    (`_EXCLUDED_KEYWORDS_RE`, masalan "gay") mos kelmaydigan tasodifiy (url, info)
    nomzodini topadi. 5 marta urinadi (kuniga bitta post shunchaki live/uzun/mos
    kelmaydigan videoga tushib qolib o'tkazib yuborilmasligi uchun), aks holda None."""
    loop = asyncio.get_running_loop()

    for _ in range(5):
        url = await loop.run_in_executor(None, random_source.pick_random_url)
        if not url:
            return None

        try:
            info = await downloader.extract_info(url)
        except downloader.DownloadError:
            cache_db.mark_random_seen(url)
            continue

        if downloader.is_live(info):
            cache_db.mark_random_seen(url)
            continue
        duration = info.get("duration")
        if duration and duration > config.MAX_DURATION_SEC:
            cache_db.mark_random_seen(url)
            continue
        if duration and duration < MIN_DURATION_SEC:
            cache_db.mark_random_seen(url)
            continue
        if _is_excluded_content(url, info):
            logger.info("random video rad etildi (man etilgan kategoriya): %s", url)
            cache_db.mark_random_seen(url)
            continue

        cache_db.mark_random_seen(url)
        return url, info

    return None


async def _pick_tag_candidate(tag: str) -> tuple[str, dict] | None:
    """`_pick_random_candidate`ning tegga cheklangan varianti (2026-08-10, foydalanuvchi
    "#tag" xabari orqali so'ragan) — faqat berilgan tegga mos (`random_source.pick_url_for_tag`)
    nomzodlar orasidan qidiradi, xuddi shu live/davomiylik/man etilgan-kategoriya
    tekshiruvlari bilan. Natija DOIM shu bitta tegdagi videolardan bo'ladi — umumiy
    /random'dan farqli, hech qachon boshqa turdagi videoga almashtirilmaydi."""
    loop = asyncio.get_running_loop()

    for _ in range(5):
        url = await loop.run_in_executor(None, random_source.pick_url_for_tag, tag)
        if not url:
            return None

        try:
            info = await downloader.extract_info(url)
        except downloader.DownloadError:
            cache_db.mark_random_seen(url)
            continue

        if downloader.is_live(info):
            cache_db.mark_random_seen(url)
            continue
        duration = info.get("duration")
        if duration and duration > config.MAX_DURATION_SEC:
            cache_db.mark_random_seen(url)
            continue
        if _is_excluded_content(url, info):
            logger.info("teg-qidiruv rad etildi (man etilgan kategoriya): %s (#%s)", url, tag)
            cache_db.mark_random_seen(url)
            continue

        cache_db.mark_random_seen(url)
        return url, info

    return None


async def _send_random_video(bot: Bot, chat_id: int, label: str = "🎲 Random video") -> None:
    """Tasodifiy (live/uzun bo'lmagan) videoni topib, mavjud navbatga qo'shadi — haqiqiy
    yuklab olish `_download_worker`da amalga oshadi, u yerda `is_random` bayrog'i orqali
    hajm cheklovi ADMIN'dan so'ramasdan avtomatik sifat/nomzod pasayishi bilan boshqariladi
    (`_download_random_with_fallback`ga qarang)."""
    candidate = await _pick_random_candidate()
    if not candidate:
        logger.warning("random video uchun mos nomzod topilmadi (manba bo'sh yoki hammasi live/uzun)")
        await bot.send_message(chat_id, "❌ Mos video topilmadi (live yoki juda uzun bo'lib chiqdi), keyinroq urinib ko'ring.")
        return

    url, _info = candidate
    # 2026-08-16: boshlang'ich sifat endi manba saytiga qarab (`_quality_ladder_for_url`)
    # aniqlanadi — XHamster 720p'dan, NoodleMagazine 480p'dan boshlaydi (haqiqiy fallback
    # zanjiri `_download_random_with_fallback` ichida, har bir candidate uchun qayta
    # hisoblanadi; bu yerdagi qiymat faqat boshlang'ich status-xabar uchun).
    quality = _quality_ladder_for_url(url)[0]
    status = await bot.send_message(chat_id, f"{label}\n⏳ Navbatga qo'shildi ({QUALITY_LABELS.get(quality, quality)})...")
    download_queue.put_nowait(
        {
            "chat_id": chat_id,
            "status_msg_id": status.message_id,
            "user_id": chat_id,
            "url": url,
            "quality": quality,
            "is_random": True,
        }
    )


async def _sleep_until_next_random_slot() -> None:
    tz = ZoneInfo(config.RANDOM_POST_TIMEZONE)
    now = datetime.datetime.now(tz)
    candidates = []
    for hour in config.RANDOM_POST_HOURS:
        candidate = now.replace(hour=hour, minute=config.RANDOM_POST_MINUTE, second=0, microsecond=0)
        if candidate <= now:
            candidate += datetime.timedelta(days=1)
        candidates.append(candidate)
    next_slot = min(candidates)
    await asyncio.sleep((next_slot - now).total_seconds())


async def _random_poster_loop(bot: Bot) -> None:
    if not config.RANDOM_POST_CHAT_ID or not config.RANDOM_POST_HOURS:
        logger.info("avtomatik random video yuborish o'chirilgan (RANDOM_POST_CHAT_ID/RANDOM_POST_HOURS bo'sh)")
        return
    while True:
        await _sleep_until_next_random_slot()
        try:
            await _send_random_video(bot, config.RANDOM_POST_CHAT_ID, label="🎲 Kunlik tasodifiy video")
        except Exception:
            logger.exception("avtomatik random video yuborishda xatolik")


# --- cookies.txt qabul qilish ---------------------------------------------------------

@router.message(F.document)
async def handle_document(message: Message) -> None:
    if not check_auth(message.from_user.id):
        return
    await message.bot.download(message.document, destination=config.COOKIES_FILE)
    await message.answer(
        f"✅ Fayl qabul qilindi va `cookies.txt` sifatida saqlandi "
        f"({message.document.file_name}, {message.document.file_size} bayt)."
    )


# --- heshteg orqali bir turdagi video qidirish (2026-08-10) ---------------------------
# Foydalanuvchi botga to'g'ridan-to'g'ri "#tag" (masalan "#milf") deb yozsa, umumiy
# /random'dan farqli — natija DOIM shu bitta tegga mos (bir turdagi) videolardan bo'ladi.
# Bu handler `handle_text`dan OLDIN ro'yxatdan o'tkazilgan — aiogram har bir update'ni
# birinchi mos keladigan filtrli handler'ga yuboradi, shuning uchun tartib muhim.
_HASHTAG_RE = re.compile(r"^#([a-zA-Z0-9_\-]{2,40})\s*$")


@router.message(F.text.regexp(r"^#\S"))
async def handle_hashtag(message: Message) -> None:
    if not check_auth(message.from_user.id):
        return
    text = (message.text or "").strip()
    m = _HASHTAG_RE.match(text)
    if not m:
        await message.answer("Iltimos, faqat bitta teg yuboring, masalan: #milf")
        return
    tag = m.group(1).lower()

    if _EXCLUDED_KEYWORDS_RE.search(tag):
        await message.answer("❌ Bunday turdagi kontent qo'llab-quvvatlanmaydi.")
        return

    status = await message.answer(f"🔎 #{tag} bo'yicha qidirilmoqda...")
    candidate = await _pick_tag_candidate(tag)
    if not candidate:
        await status.edit_text(f"❌ #{tag} bo'yicha mos video topilmadi (yo'q, live yoki juda uzun bo'lib chiqdi).")
        return

    url, info = candidate
    quality = _quality_ladder_for_url(url)[0]
    title = (info.get("title") or url)[:100]
    await status.edit_text(
        f"🎯 #{tag}: {title}\n⏳ Navbatga qo'shildi ({QUALITY_LABELS.get(quality, quality)})..."
    )
    download_queue.put_nowait(
        {
            "chat_id": status.chat.id,
            "status_msg_id": status.message_id,
            "user_id": message.from_user.id,
            "url": url,
            "quality": quality,
            # 2026-08-16: ilgari bu yerda is_random yo'q edi — nomzod format xatosi bilan
            # (masalan XHamster "Requested format is not available", _classify_error'da
            # noto'g'ri "Video mavjud emas yoki o'chirilgan" deb ko'rsatiladigan) yiqilsa,
            # foydalanuvchiga to'g'ridan-to'g'ri xato chiqib, qayta urinilmasdan to'xtar edi.
            # Endi /random bilan bir xil fallback ishlatiladi (pastroq sifat -> yangi nomzod),
            # faqat pick_candidate shu TEGGA cheklangan bo'lgani uchun natija baribir doim
            # shu tegdan bo'ladi (umumiy tasodifiy havuzga hech qachon o'tmaydi).
            "is_random": True,
            "pick_candidate": functools.partial(_pick_tag_candidate, tag),
        }
    )


# --- havola qabul qilish -------------------------------------------------------------

@router.message(F.text)
async def handle_text(message: Message) -> None:
    if not check_auth(message.from_user.id):
        return
    import panel
    if message.from_user.id in panel._pending_action:
        if await panel.handle_pending_text(message):
            return
    if await fill.handle_pending_text(message):
        return
    text = (message.text or "").strip()
    match = URL_RE.search(text)
    if not match:
        await message.answer("Iltimos, to'g'ri havola (http:// yoki https://) yuboring.")
        return

    url = match.group(0)
    status = await message.answer("🔎 Havola tekshirilmoqda...")
    try:
        info = await downloader.extract_info(url)
    except downloader.DownloadError as e:
        log_attempt(message.from_user.id, url, "-", f"xatolik: {e}")
        await status.edit_text(f"❌ {e}")
        return
    except Exception:
        logger.exception("extract_info kutilmagan xatolik")
        log_attempt(message.from_user.id, url, "-", "xatolik: kutilmagan")
        await status.edit_text("❌ Havolani tekshirishda xatolik yuz berdi.")
        return

    if downloader.is_live(info):
        log_attempt(message.from_user.id, url, "-", "rad etildi: live-stream")
        await status.edit_text(
            "🔴 Bu live oqim. Live-efirlarni real vaqtda yuklab bo'lmaydi — "
            "efir tugagandan keyin qayta urinib ko'ring."
        )
        return

    duration = info.get("duration")
    if duration and duration > config.MAX_DURATION_SEC:
        log_attempt(message.from_user.id, url, "-", f"rad etildi: davomiylik {duration}s > limit")
        await status.edit_text(
            f"❌ Video juda uzun ({duration // 60} daqiqa) — limit {config.MAX_DURATION_SEC // 60} daqiqa."
        )
        return

    host = (urlparse(url).hostname or "").lower()
    if any(h in host for h in config.AUTO_FETCH_HOSTS):
        quality = config.AUTO_FETCH_QUALITY
        await status.edit_text(f"⏳ Avtomatik navbatga qo'shildi ({QUALITY_LABELS.get(quality, quality)})...")
        download_queue.put_nowait(
            {
                "chat_id": status.chat.id,
                "status_msg_id": status.message_id,
                "user_id": message.from_user.id,
                "url": url,
                "quality": quality,
            }
        )
        return

    url_key = uuid.uuid4().hex[:10]
    _url_registry[url_key] = url
    title = info.get("title") or url
    await status.edit_text(
        f"🎞 {title[:150]}\n\nQaysi sifatda yuklab olamiz?", reply_markup=quality_markup(url_key)
    )


# --- sifat tanlash / yuklab olish -----------------------------------------------------

@router.callback_query(F.data.startswith("dl:"))
async def handle_quality_choice(callback: CallbackQuery) -> None:
    if not check_auth(callback.from_user.id):
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    _, quality, url_key = callback.data.split(":", 2)
    url = _url_registry.get(url_key)
    if not url:
        await callback.answer("Bu so'rov eskirgan, havolani qayta yuboring.", show_alert=True)
        return

    await callback.answer()
    await callback.message.edit_text(f"⏳ Navbatga qo'shildi ({QUALITY_LABELS.get(quality, quality)})...")
    download_queue.put_nowait(
        {
            "chat_id": callback.message.chat.id,
            "status_msg_id": callback.message.message_id,
            "user_id": callback.from_user.id,
            "url": url,
            "quality": quality,
        }
    )


# --- hajm cheklovi / admin tasdig'i -----------------------------------------------------

@router.callback_query(F.data.startswith("admsize:"))
async def handle_admin_size_decision(callback: CallbackQuery) -> None:
    if config.ADMIN_ID and callback.from_user.id != config.ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    _, decision, req_id = callback.data.split(":", 2)
    fut = _pending_approvals.get(req_id)
    if not fut or fut.done():
        await callback.answer("Bu so'rov eskirgan yoki allaqachon hal qilingan.", show_alert=True)
        return

    fut.set_result(decision == "ok")
    await callback.answer("✅ Qabul qilindi" if decision == "ok" else "❌ Bekor qilindi")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


async def _request_admin_size_approval(bot: Bot, user_id: int, url: str, quality: str, size_mb: float) -> bool:
    """Adminga hajm haqida xabar yuborib, tugma orqali javobini kutadi. Admin sozlanmagan,
    xabar yuborib bo'lmagan yoki belgilangan vaqtda javob bermagan bo'lsa — False."""
    if not config.ADMIN_ID:
        return False

    req_id = uuid.uuid4().hex[:10]
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _pending_approvals[req_id] = fut

    markup = InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="✅ Davom et", callback_data=f"admsize:ok:{req_id}"),
            InlineKeyboardButton(text="❌ Bekor qil", callback_data=f"admsize:no:{req_id}"),
        ]]
    )
    minutes = config.ADMIN_APPROVAL_TIMEOUT_SEC // 60
    try:
        await bot.send_message(
            config.ADMIN_ID,
            f"⚠️ Katta video ({size_mb:.0f}MB, limit {config.SIZE_WARN_MB}MB'dan oshdi)\n"
            f"👤 user_id: {user_id}\n🔗 {url}\n🎚 sifat: {QUALITY_LABELS.get(quality, quality)}\n\n"
            f"{minutes} daqiqa ichida javob berilmasa avtomatik bekor qilinadi.",
            reply_markup=markup,
        )
    except Exception:
        logger.exception("adminga hajm tasdig'i xabarini yuborib bo'lmadi")
        _pending_approvals.pop(req_id, None)
        return False

    try:
        return await asyncio.wait_for(fut, timeout=config.ADMIN_APPROVAL_TIMEOUT_SEC)
    except asyncio.TimeoutError:
        return False
    finally:
        _pending_approvals.pop(req_id, None)


def _make_size_check_cb(bot: Bot, chat_id: int, status_msg_id: int, user_id: int, url: str, quality: str):
    """2026-08-16: ilgari SIZE_WARN_MB'dan oshsa ADMIN'dan tasdiq so'rab, javob kutib
    turardi (`_request_admin_size_approval`, 5 daqiqagacha). Foydalanuvchi so'rovi bilan
    bu butunlay olib tashlandi — endi admin tasdig'i UMUMAN so'ralmaydi, faqat bitta qattiq
    chegara (`SIZE_HARD_LIMIT_MB`, ~1.1GB) bor: shundan oshsa so'rovsiz avtomatik bekor
    qilinadi (xuddi random/tag oqimidagi kabi), aks holda darhol davom etadi."""
    async def _size_check(total_bytes: int) -> bool:
        size_mb = total_bytes / (1024 * 1024)

        if size_mb > config.SIZE_HARD_LIMIT_MB:
            log_attempt(user_id, url, quality, f"rad etildi: {size_mb:.0f}MB > limit")
            try:
                await bot.edit_message_text(
                    f"❌ Video juda katta ({size_mb:.0f}MB > {config.SIZE_HARD_LIMIT_MB}MB limit), bekor qilindi.",
                    chat_id=chat_id, message_id=status_msg_id,
                )
            except Exception:
                pass
            if config.ADMIN_ID:
                try:
                    await bot.send_message(
                        config.ADMIN_ID,
                        f"🚫 Limitdan o'tdi ({size_mb:.0f}MB > {config.SIZE_HARD_LIMIT_MB}MB)\n"
                        f"👤 user_id: {user_id}\n🔗 {url}",
                    )
                except Exception:
                    pass
            return False

        return True

    return _size_check


# --- /random uchun admin so'ramasdan hajm boshqaruvi (sifat/nomzod pasayishi) -----------

def _quality_ladder_for_url(url: str) -> list[str]:
    """2026-08-16 (foydalanuvchi so'rovi): sifat tartibi endi MANBA SAYTIGA qarab
    aniqlanadi — XHamster odatda past (≤480p) format taklif qilmaydi (sinovda ko'p
    video faqat 720p'da bor edi), shuning uchun 720p'dan boshlanadi, keyin 480p'ga
    tushadi. NoodleMagazine'da esa 480p asosiy, 360p — hajm/format muammosidagi zaxira.
    Ro'yxatdagi keyingi qiymat(lar) — SHU candidate uchun hajm/format muammosida
    sinaladigan pastroq variant; tugasa (`_download_random_with_fallback`da) butunlay
    yangi nomzodga o'tiladi."""
    host = urlparse(url).netloc.lower()
    if "xhamster" in host:
        return ["720p", "480p"]
    if "noodlemagazine" in host:
        return ["480p", "360p"]
    fallback = config.AUTO_FETCH_QUALITY if config.AUTO_FETCH_QUALITY in ("360p", "480p", "720p") else "360p"
    return [fallback]


def _make_random_size_check_cb(bot: Bot, chat_id: int, status_msg_id: int, url: str, quality: str, terminal: dict):
    """Oddiy `_make_size_check_cb`dan farqi — SIZE_WARN_MB'dan oshganda ADMIN'dan
    tasdiq SO'RALMAYDI, shunchaki bekor qilinadi (chaqiruvchi tomon pastroq sifat yoki
    boshqa nomzod bilan qayta urinadi). SIZE_HARD_LIMIT_MB'dan oshsa xuddi oddiy oqimdagidek
    foydalanuvchiga xabar beriladi va `terminal["hit"]=True` orqali chaqiruvchiga bu holat
    qayta urinib bo'lmaydigan yakuniy xatolik ekani bildiriladi."""

    async def _size_check(total_bytes: int) -> bool:
        size_mb = total_bytes / (1024 * 1024)

        if size_mb > config.SIZE_HARD_LIMIT_MB:
            terminal["hit"] = True
            log_attempt(chat_id, url, quality, f"rad etildi: {size_mb:.0f}MB > hard limit (random)")
            try:
                await bot.edit_message_text(
                    f"❌ Video juda katta ({size_mb:.0f}MB) — Telegram limitidan oshdi, bekor qilindi.",
                    chat_id=chat_id, message_id=status_msg_id,
                )
            except Exception:
                pass
            return False

        if size_mb > config.SIZE_WARN_MB:
            log_attempt(
                chat_id, url, quality,
                f"o'tkazib yuborildi: {size_mb:.0f}MB > {config.SIZE_WARN_MB}MB (random, admin so'ralmadi)",
            )
            return False

        return True

    return _size_check


async def _download_random_with_fallback(
    bot: Bot, chat_id: int, status_msg_id: int, url: str, quality: str,
    pick_candidate=_pick_random_candidate,
) -> tuple["downloader.DownloadResult", str, str]:
    """/random oqimi uchun yuklab olish: 1GB (SIZE_WARN_MB)'dan oshib ketsa ADMIN'dan
    so'ramasdan avval pastroq sifatga (480p->360p), keyin (360p'da ham oshsa) butunlay
    boshqa nomzodga o'tadi (3 marta), toki mos hajmdagi video topilmaguncha. Nomzod format
    xatosi (masalan "Requested format is not available") bilan yiqilganda ham xuddi shunday
    darhol keyingi nomzodga o'tiladi.
    Muvaffaqiyatli bo'lganda haqiqiy yuklangan (url, quality) ham qaytariladi — bular
    boshlang'ich navbatga qo'shilgan qiymatlardan farq qilishi mumkin (nomzod almashgan bo'lsa).

    `pick_candidate` — keyingi nomzodni tanlaydigan async funksiya (argumentsiz chaqiriladi,
    `(url, info)` yoki `None` qaytaradi). Standart `_pick_random_candidate` — umumiy tasodifiy
    havuzdan tanlaydi (/random va kunlik avto-post uchun). `#teg` orqali yuklashda esa
    `functools.partial(_pick_tag_candidate, tag)` beriladi — shunda fallback ham DOIM
    shu tegga mos nomzodlardan bo'ladi, umumiy tasodifiy havuzga sirg'alib ketmaydi.

    `quality` parametri (2026-08-16'dan beri) faqat chaqiruvchiga qaytariladigan boshlang'ich
    ma'lumot/status-xabar uchun — haqiqiy sifat tanlovi endi har bir candidate uchun
    `_quality_ladder_for_url(current_url)` orqali MANBA SAYTIGA qarab avtomatik aniqlanadi."""
    current_url = url
    # Nima uchun oxir-oqibat yiqilganini kuzatib boramiz — yakuniy xabar shu sababga
    # qarab tanlanadi (2026-08-16: ilgari har doim "hajmdan oshdi" deb yozilar edi,
    # aslida ko'p hollarda haqiqiy sabab format topilmasligi yoki nomzodlar tugashi edi).
    last_error_msg: str | None = None
    exhausted_reason = "size"  # standart taxmin — hech qanday DownloadError/candidate-tugash bo'lmasa

    for _ in range(3):
        for q in _quality_ladder_for_url(current_url):
            label = QUALITY_LABELS.get(q, q)

            async def progress_cb(pct: int, _label=label):
                try:
                    await bot.edit_message_text(
                        f"⬇️ Yuklanmoqda ({_label})... {pct}%", chat_id=chat_id, message_id=status_msg_id
                    )
                except Exception:
                    pass

            terminal = {"hit": False}
            size_check_cb = _make_random_size_check_cb(bot, chat_id, status_msg_id, current_url, q, terminal)
            try:
                result = await downloader.download(current_url, q, progress_cb, size_check_cb)
                return result, current_url, q
            except downloader.DownloadAborted:
                if terminal["hit"]:
                    raise
                exhausted_reason = "size"
                continue
            except downloader.DownloadError as exc:
                # Hajmdan boshqa sabab (format topilmadi, video o'chirilgan va h.k.) —
                # shu URL'ning o'zi buzuq, pastroq sifat bilan qayta urinish foydasiz,
                # to'g'ridan-to'g'ri yangi nomzodga o'tiladi.
                log_attempt(chat_id, current_url, q, f"xatolik (random, boshqa nomzodga o'tildi): {exc}")
                last_error_msg = str(exc)
                exhausted_reason = "error"
                break

        candidate = await pick_candidate()
        if not candidate:
            exhausted_reason = "no_candidates"
            break
        current_url, _ = candidate

    if exhausted_reason == "error":
        text = f"❌ Mos nomzod topilmadi (oxirgi sabab: {last_error_msg}), keyinroq urinib ko'ring."
    elif exhausted_reason == "no_candidates":
        text = "❌ Mos nomzod topilmadi (manba shu payt uchun tugadi), keyinroq urinib ko'ring."
    else:
        text = "❌ Mos hajmdagi nomzod topilmadi (barchasi limitdan katta chiqdi), keyinroq urinib ko'ring."

    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=status_msg_id)
    except Exception:
        pass
    raise downloader.DownloadAborted(f"Barcha nomzodlar muvaffaqiyatsiz tugadi (random, sabab={exhausted_reason}).")


# --- yuklab olish navbati (worker pool) ------------------------------------------------

async def _try_send_from_cache(bot: Bot, chat_id: int, url: str, quality: str) -> bool:
    """Kesh'da bor bo'lsa, storage kanaldan foydalanuvchiga copy_message bilan yuboradi
    (qayta yuklab olmasdan). Muvaffaqiyatli bo'lsa True qaytaradi."""
    if not config.STORAGE_CHANNEL_ID:
        return False
    if chat_id == int(config.STORAGE_CHANNEL_ID):
        # So'ralayotgan manzilning o'zi STORAGE_CHANNEL (2026-08-16, RANDOM_POST_CHAT_ID
        # arxiv kanalining o'ziga tenglashtirilgan holatda) — videoni o'ziga "copy" qilish
        # mantiqsiz/keraksiz. Oddiy yuklab olish yo'liga tushadi, u yerda dest_chat_id==chat_id
        # bo'lganda takroriy copy_message alohida oldi olingan (pastga qarang).
        return False
    cached = cache_db.get(url, quality)
    if not cached:
        return False
    video_msg_id, photo_msg_id = cached
    try:
        await bot.copy_message(chat_id, config.STORAGE_CHANNEL_ID, video_msg_id)
        if photo_msg_id:
            await bot.copy_message(chat_id, config.STORAGE_CHANNEL_ID, photo_msg_id)
        return True
    except Exception:
        # Kanaldagi xabar o'chirilgan yoki boshqa sabab bilan topilmadi — eskirgan
        # kesh yozuvini o'chirib, oddiy yuklab olishga qaytamiz.
        logger.warning("kesh'dan yuborib bo'lmadi (%s, %s), qayta yuklanadi", url, quality)
        cache_db.delete(url, quality)
        return False


async def _download_worker(bot: Bot, worker_id: int) -> None:
    while True:
        item = await download_queue.get()
        chat_id = item["chat_id"]
        status_msg_id = item["status_msg_id"]
        quality = item["quality"]
        url = item["url"]
        video_path = None
        thumb_path = None
        try:
            if await _try_send_from_cache(bot, chat_id, url, quality):
                try:
                    await bot.delete_message(chat_id, status_msg_id)
                except Exception:
                    pass
                log_attempt(item["user_id"], url, quality, "keshdan yuborildi")
                continue

            if item.get("is_random"):
                pick_candidate = item.get("pick_candidate", _pick_random_candidate)
                result, url, quality = await _download_random_with_fallback(
                    bot, chat_id, status_msg_id, url, quality, pick_candidate
                )
            else:
                label = QUALITY_LABELS.get(quality, quality)

                async def progress_cb(pct: int, _chat_id=chat_id, _msg_id=status_msg_id, _label=label):
                    try:
                        await bot.edit_message_text(
                            f"⬇️ Yuklanmoqda ({_label})... {pct}%", chat_id=_chat_id, message_id=_msg_id
                        )
                    except Exception:
                        pass

                size_check_cb = _make_size_check_cb(bot, chat_id, status_msg_id, item["user_id"], url, quality)
                result = await downloader.download(url, quality, progress_cb, size_check_cb)
            video_path = result.path
            thumb_path = result.thumbnail

            size_mb = os.path.getsize(video_path) / (1024 * 1024)
            if size_mb > config.MAX_FILE_SIZE_MB:
                await bot.edit_message_text(
                    f"❌ Fayl juda katta ({size_mb:.0f}MB, limit {config.MAX_FILE_SIZE_MB}MB).",
                    chat_id=chat_id, message_id=status_msg_id,
                )
                log_attempt(item["user_id"], url, quality, f"rad etildi: {size_mb:.0f}MB > limit")
                continue

            # Diqqat: bu try/except ATAYLAB — agar flood-control (TelegramRetryAfter)
            # yoki boshqa vaqtinchalik xato shu "kosmetik" statusni yangilashda chiqsa,
            # ALLAQACHON yuklab olingan video baribir yuborilishi kerak (pastdagi
            # send_video davom etadi). Ilgari bu qator himoyalanmagan edi — flood-control
            # shu yerda chiqsa, butun urinish `except Exception` blokiga tushib, video
            # hech qachon yuborilmasdan diskdan o'chirilar edi (2026-08-10, video-downloader-2
            # kanalga to'g'ridan-to'g'ri post qilgani uchun bunga tez-tez duch kelgan).
            try:
                await bot.edit_message_text("📤 Yuborilmoqda...", chat_id=chat_id, message_id=status_msg_id)
            except Exception:
                pass
            input_file = FSInputFile(video_path)
            thumb_file = FSInputFile(thumb_path) if thumb_path else None

            dest_chat_id = int(config.STORAGE_CHANNEL_ID) if config.STORAGE_CHANNEL_ID else chat_id
            sent_video = await bot.send_video(
                dest_chat_id,
                video=input_file,
                supports_streaming=True,
                duration=result.duration,
                width=result.width,
                height=result.height,
                thumbnail=thumb_file,
            )
            # 2026-12-08 (foydalanuvchi so'rovi, hozircha keraksiz): kanalga video bilan
            # birga alohida rasm/photo post qilish o'chirildi. Video o'zining ichidagi
            # preview-kadri (`thumbnail=thumb_file`, yuqorida) bilan ketadi, shuning uchun
            # alohida xabar shart emas. `sent_photo` pastda `None` sifatida ishlatiladi —
            # qayta yoqish uchun shunchaki pastdagi qatorni qaytarish kifoya.
            sent_photo = None

            if config.STORAGE_CHANNEL_ID:
                # chat_id == dest_chat_id bo'lsa (2026-08-16, RANDOM_POST_CHAT_ID storage
                # kanalining o'ziga tenglashtirilgan holat) — video allaqachon aynan shu
                # kanalda, o'ziga qayta copy_message qilish ikki marta post bo'lib qolishga
                # olib kelardi. Kesh esa baribir saqlanadi (boshqa chat kelajakda shu URL'ni
                # so'rasa foydalanish uchun).
                if chat_id != dest_chat_id:
                    await bot.copy_message(chat_id, dest_chat_id, sent_video.message_id)
                    if sent_photo:
                        await bot.copy_message(chat_id, dest_chat_id, sent_photo.message_id)
                cache_db.save(
                    url, quality, sent_video.message_id, sent_photo.message_id if sent_photo else None
                )

            try:
                await bot.delete_message(chat_id, status_msg_id)
            except Exception:
                pass
            log_attempt(item["user_id"], url, quality, "muvaffaqiyatli")

        except downloader.DownloadAborted:
            # Xabar (foydalanuvchi + admin) va log allaqachon size_check_cb ichida yuborilgan.
            pass
        except downloader.DownloadError as e:
            try:
                await bot.edit_message_text(f"❌ {e}", chat_id=chat_id, message_id=status_msg_id)
            except Exception:
                pass
            log_attempt(item["user_id"], url, quality, f"xatolik: {e}")
        except Exception:
            logger.exception("yuklab olish worker xatoligi")
            try:
                await bot.edit_message_text(
                    "❌ Kutilmagan xatolik yuz berdi.", chat_id=chat_id, message_id=status_msg_id
                )
            except Exception:
                pass
            log_attempt(item["user_id"], url, quality, "xatolik: kutilmagan")
        finally:
            if video_path and os.path.exists(video_path):
                os.remove(video_path)
            if thumb_path and os.path.exists(thumb_path):
                os.remove(thumb_path)
            download_queue.task_done()


async def on_startup(bot: Bot) -> None:
    for i in range(config.MAX_CONCURRENT_DOWNLOADS):
        asyncio.create_task(_download_worker(bot, i))
    asyncio.create_task(_random_poster_loop(bot))
    logger.info(
        "Bot ishga tushdi. Parallel yuklab olish: %s, local API: %s",
        config.MAX_CONCURRENT_DOWNLOADS, "ha" if config.LOCAL_API_URL else "yo'q",
    )


def build_bot() -> Bot:
    if config.LOCAL_API_URL:
        # Konteyner ichida /var/lib/telegram-bot-api ga yozadi, bu host'da
        # /var/lib/docker/volumes/telegram-api-data/_data ga mos keladi (rasm-kes'dagi
        # bilan bir xil andoza) — shu wrapper bo'lmasa bot.download() foydalanuvchidan
        # kelgan fayllarni (masalan cookies.txt) FileNotFoundError bilan olib bo'lmaydi.
        wrapper = SimpleFilesPathWrapper(
            server_path=Path("/var/lib/telegram-bot-api"),
            local_path=Path("/var/lib/docker/volumes/telegram-api-data/_data"),
        )
        api_server = TelegramAPIServer.from_base(
            config.LOCAL_API_URL, is_local=True, wrap_local_file=wrapper
        )
        session = AiohttpSession(api=api_server, timeout=180)
        return Bot(token=config.BOT_TOKEN, session=session)
    return Bot(token=config.BOT_TOKEN)


import panel  # fayl oxirida — panel.py o'zi "import bot" qiladi (aylanma import,
# funksiya ichida ishlatiladigan nomlar bot.py to'liq yuklangandan keyin kerak bo'ladi)
router.include_router(panel.router)


async def main() -> None:
    bot = build_bot()
    dp = Dispatcher()
    # fill.router BARCHA boshqa routerlardan oldin ulanishi shart — aks holda
    # panel.py'dagi F.data.startswith("adm:") umumiy handleri "adm:fill"ni yutib yuboradi.
    fill.setup(dp)
    dp.include_router(router)
    dp.startup.register(on_startup)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
