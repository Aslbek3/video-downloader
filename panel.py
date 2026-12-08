"""Admin uchun tugmali boshqaruv paneli — sof UI qatlami.

Mavjud funksiyalar (kanal ulash/uzish, admin qo'shish, /random, sifat tekshiruvi)
mantig'i bu yerda qayta yozilmaydi — `bot.py`dagi umumiy funksiyalarga (`_do_*`)
yoki `quality.py`ga murojaat qilinadi. Bitta panel xabari bor, u doim `edit_text`
bilan qayta chiziladi; xabar `message_id`si `cache_db.panel_state` jadvalida
saqlanadi, shuning uchun restartdan keyin ham o'sha xabar tahrirlanadi.

Avtomatik/ommaviy kontent yig'ish (fill-loop, manba skreyping) BU YERDA YO'Q —
ataylab qo'shilmagan.
"""
import asyncio
import datetime
import html
import logging
import os
import re
import uuid
from urllib.parse import urlparse

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import cache_db
import config
import quality

logger = logging.getLogger(__name__)

router = Router()

# user_id -> kutilayotgan amal nomi ("setchannel" / "addadmin" / "qualitycheck").
# FSM emas, oddiy lug'at — keyingi matn/video xabari shu sifatida talqin qilinadi.
_pending_action: dict[int, str] = {}

_locks: dict[tuple, asyncio.Lock] = {}


def _lock_for(admin_id: int, action: str) -> asyncio.Lock:
    key = (admin_id, action)
    if key not in _locks:
        _locks[key] = asyncio.Lock()
    return _locks[key]


# --- downloads.log'ni parse qilish (yangi jadval yo'q, mavjud log o'qiladi) -----------

_LOG_LINE_RE = re.compile(
    r"^user=(?P<user>\S+) quality=(?P<quality>\S+) result=(?P<result>.*) url=(?P<url>\S+)$"
)


def _read_log_entries() -> list[dict]:
    path = config.DOWNLOADS_LOG_FILE
    entries: list[dict] = []
    if not os.path.exists(path):
        return entries
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.rstrip("\n")
            if "\t" not in line:
                continue
            ts_str, rest = line.split("\t", 1)
            m = _LOG_LINE_RE.match(rest)
            if not m:
                continue
            try:
                ts = datetime.datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S,%f")
            except ValueError:
                continue
            result = m.group("result")
            if result.startswith("muvaffaqiyatli") or result.startswith("keshdan"):
                bucket = "ok"
            elif result.startswith("xatolik"):
                bucket = "error"
            elif result.startswith("rad etildi"):
                bucket = "rejected"
            else:
                bucket = "other"
            entries.append({"ts": ts, "result": result, "bucket": bucket, "url": m.group("url")})
    return entries


def _summarize(items: list[dict]) -> tuple[int, int, int, int, float]:
    ok = sum(1 for e in items if e["bucket"] == "ok")
    err = sum(1 for e in items if e["bucket"] == "error")
    rej = sum(1 for e in items if e["bucket"] == "rejected")
    total = len(items)
    pct = (ok / total * 100) if total else 0.0
    return ok, err, rej, total, pct


async def _channel_label(bot: Bot) -> str:
    if not config.STORAGE_CHANNEL_ID:
        return "ulanmagan"
    try:
        chat = await bot.get_chat(config.STORAGE_CHANNEL_ID)
        return f"{html.escape(chat.title or '')} ({config.STORAGE_CHANNEL_ID})"
    except Exception:
        return f"{config.STORAGE_CHANNEL_ID} (nomi olinmadi)"


# --- ekranlar ---------------------------------------------------------------------------

async def _render_main(bot: Bot) -> tuple[str, InlineKeyboardMarkup]:
    entries = _read_log_entries()
    now = datetime.datetime.now()
    today = [e for e in entries if e["ts"] >= now - datetime.timedelta(hours=24)]
    n_ok, n_err, n_rej, _, _ = _summarize(today)
    channel_label = await _channel_label(bot)
    admins_count = len(config.ALLOWED_USER_IDS)

    text = (
        "🎛 <b>Boshqaruv paneli</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"📊 Bugun: {n_ok} yuklandi, {n_err + n_rej} xato\n"
        f"🔌 Kanal: {channel_label}\n"
        f"👥 Adminlar: {admins_count}\n"
        "━━━━━━━━━━━━━━━━"
    )
    buttons = [
        [
            InlineKeyboardButton(text="📊 Statistika", callback_data="adm:stats"),
            InlineKeyboardButton(text="🎲 Random", callback_data="adm:random"),
        ],
        [
            InlineKeyboardButton(text="🔌 Kanal", callback_data="adm:channel"),
            InlineKeyboardButton(text="👥 Adminlar", callback_data="adm:admins"),
        ],
        [
            InlineKeyboardButton(text="⚙️ Sozlamalar", callback_data="adm:settings"),
            InlineKeyboardButton(text="📜 Loglar", callback_data="adm:logs"),
        ],
        [InlineKeyboardButton(text="🔍 Faylni tekshir", callback_data="adm:check")],
        [InlineKeyboardButton(text="▶️ To'ldirish", callback_data="adm:fill")],
        [InlineKeyboardButton(text="🔄 Yangilash", callback_data="adm:main")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


async def _render_stats() -> tuple[str, InlineKeyboardMarkup]:
    entries = _read_log_entries()
    now = datetime.datetime.now()

    def _window(hours: float) -> list[dict]:
        cutoff = now - datetime.timedelta(hours=hours)
        return [e for e in entries if e["ts"] >= cutoff]

    today, week = _window(24), _window(24 * 7)
    ok1, err1, rej1, _, pct1 = _summarize(today)
    ok7, err7, rej7, _, pct7 = _summarize(week)
    okA, errA, rejA, _, pctA = _summarize(entries)

    by_host: dict[str, list] = {}
    for e in week:
        host = urlparse(e["url"]).hostname or "?"
        by_host.setdefault(host, []).append(e)
    host_lines = []
    for host, items in sorted(by_host.items(), key=lambda kv: -len(kv[1])):
        ok, _, _, tot, pct = _summarize(items)
        host_lines.append(f"  {html.escape(host)}: {ok}/{tot} ({pct:.0f}%)")

    text = (
        "📊 <b>Statistika</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"Bugun (24s): {ok1} OK, {err1} xato, {rej1} rad ({pct1:.0f}%)\n"
        f"7 kun: {ok7} OK, {err7} xato, {rej7} rad ({pct7:.0f}%)\n"
        f"Jami (logda): {okA} OK, {errA} xato, {rejA} rad ({pctA:.0f}%)\n"
        "\nManba bo'yicha (7 kun):\n"
        + ("\n".join(host_lines) if host_lines else "  (ma'lumot yo'q)")
        + "\n━━━━━━━━━━━━━━━━\n"
        "<i>Eslatma: downloads.log yuklash vaqtini saqlamaydi, shu sababli o'rtacha vaqt ko'rsatilmaydi.</i>"
    )
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Yangilash", callback_data="adm:stats")],
            [InlineKeyboardButton(text="‹ Orqaga", callback_data="adm:main")],
        ]
    )
    return text, markup


async def _render_channel(bot: Bot) -> tuple[str, InlineKeyboardMarkup]:
    label = await _channel_label(bot)
    text = f"🔌 <b>Kanal</b>\n━━━━━━━━━━━━━━━━\nHolat: {label}\n━━━━━━━━━━━━━━━━"
    if config.STORAGE_CHANNEL_ID:
        buttons = [[InlineKeyboardButton(text="🔌 Uzish", callback_data="adm:channel:disconnect")]]
    else:
        buttons = [[InlineKeyboardButton(text="🔗 Ulash", callback_data="adm:channel:connect")]]
    buttons.append([InlineKeyboardButton(text="‹ Orqaga", callback_data="adm:main")])
    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


def _render_admins() -> tuple[str, InlineKeyboardMarkup]:
    ids = config.ALLOWED_USER_IDS
    lines = "\n".join(f"  {i}" for i in ids) if ids else "  (ro'yxat bo'sh — bot hammaga ochiq)"
    text = f"👥 <b>Adminlar</b>\n━━━━━━━━━━━━━━━━\n{lines}\n━━━━━━━━━━━━━━━━"
    buttons = [
        [InlineKeyboardButton(text=f"❌ {i}", callback_data=f"adm:admins:remove:{i}")] for i in ids
    ]
    buttons.append([InlineKeyboardButton(text="➕ Qo'shish", callback_data="adm:admins:add")])
    buttons.append([InlineKeyboardButton(text="‹ Orqaga", callback_data="adm:main")])
    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


def _render_settings() -> tuple[str, InlineKeyboardMarkup]:
    text = (
        "⚙️ <b>Sozlamalar</b> (faqat ko'rish)\n"
        "━━━━━━━━━━━━━━━━\n"
        f"MAX_FILE_SIZE_MB: {config.MAX_FILE_SIZE_MB}\n"
        f"MAX_CONCURRENT_DOWNLOADS: {config.MAX_CONCURRENT_DOWNLOADS}\n"
        f"RANDOM_POST_HOURS: {', '.join(map(str, config.RANDOM_POST_HOURS))}\n"
        f"SIZE_HARD_LIMIT_MB: {config.SIZE_HARD_LIMIT_MB}\n"
        "━━━━━━━━━━━━━━━━"
    )
    markup = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="‹ Orqaga", callback_data="adm:main")]]
    )
    return text, markup


def _render_logs() -> tuple[str, InlineKeyboardMarkup]:
    path = config.DOWNLOADS_LOG_FILE
    lines: list[str] = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = [l.rstrip("\n") for l in f if l.strip()]
    last = lines[-10:]
    body = html.escape("\n".join(last)) if last else "(bo'sh)"
    text = f"📜 <b>Loglar</b> (oxirgi {len(last)} qator)\n<pre>{body}</pre>"
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Yangilash", callback_data="adm:logs")],
            [InlineKeyboardButton(text="‹ Orqaga", callback_data="adm:main")],
        ]
    )
    return text, markup


# --- panel xabarini chiqarish/tahrirlash ------------------------------------------------

async def open_panel(bot: Bot, chat_id: int, admin_id: int) -> None:
    text, markup = await _render_main(bot)
    msg_id = cache_db.get_panel_msg_id(admin_id)
    if msg_id:
        try:
            await bot.edit_message_text(
                text, chat_id=chat_id, message_id=msg_id, reply_markup=markup, parse_mode="HTML"
            )
            return
        except Exception:
            pass  # eski xabar topilmadi/o'chirilgan — yangisini yuboramiz
    sent = await bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    cache_db.set_panel_msg_id(admin_id, sent.message_id)


async def _refresh_panel(bot: Bot, admin_id: int, screen: str) -> None:
    """Matn orqali (callback emas) amalga oshirilgan o'zgarishdan keyin panelni yangilaydi."""
    msg_id = cache_db.get_panel_msg_id(admin_id)
    if not msg_id:
        return
    if screen == "channel":
        text, markup = await _render_channel(bot)
    elif screen == "admins":
        text, markup = _render_admins()
    else:
        text, markup = await _render_main(bot)
    try:
        await bot.edit_message_text(
            text, chat_id=admin_id, message_id=msg_id, reply_markup=markup, parse_mode="HTML"
        )
    except Exception:
        logger.exception("panelni yangilashda xato")


async def _edit(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup) -> None:
    try:
        await callback.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
    except TelegramBadRequest as e:
        # "message is not modified" — admin bir xil ekranni qayta ochganda/bosganda
        # Telegram shunday javob beradi, bu xato emas, loglanmasligi kerak.
        if "message is not modified" not in str(e):
            logger.exception("panel ekranini tahrirlashda xato")
    except Exception:
        logger.exception("panel ekranini tahrirlashda xato")


# --- /admin callback dispatcheri ---------------------------------------------------------

@router.callback_query(F.data.startswith("adm:"))
async def handle_admin_callback(callback: CallbackQuery) -> None:
    if callback.from_user.id != config.ADMIN_ID:
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    await callback.answer()  # spinner darhol to'xtaydi

    import bot as bot_module  # aylanma import — faqat funksiya ichida, bot.py to'liq yuklanganidan keyin chaqiriladi

    parts = (callback.data or "").split(":")
    action = parts[1] if len(parts) > 1 else "main"
    bot_: Bot = callback.bot
    admin_id = callback.from_user.id

    if action == "main":
        text, markup = await _render_main(bot_)
        await _edit(callback, text, markup)

    elif action == "stats":
        text, markup = await _render_stats()
        await _edit(callback, text, markup)

    elif action == "random":
        async with _lock_for(admin_id, "random"):
            await bot_module._send_random_video(bot_, callback.message.chat.id, label="🎲 Random video (panel)")
        text, markup = await _render_main(bot_)
        await _edit(callback, text, markup)

    elif action == "channel":
        sub = parts[2] if len(parts) > 2 else None
        if sub == "disconnect":
            async with _lock_for(admin_id, "channel"):
                bot_module._do_unsetchannel()
        elif sub == "connect":
            _pending_action[admin_id] = "setchannel"
            await callback.message.answer(
                "🔗 Kanal ID yuboring (masalan -1001234567890).\n"
                "Avval botni shu kanalga ADMIN qilib qo'shing."
            )
        text, markup = await _render_channel(bot_)
        await _edit(callback, text, markup)

    elif action == "admins":
        sub = parts[2] if len(parts) > 2 else None
        if sub == "add":
            _pending_action[admin_id] = "addadmin"
            await callback.message.answer("➕ Yangi admin ID yuboring (raqam).")
        elif sub == "remove" and len(parts) > 3:
            try:
                target_id = int(parts[3])
            except ValueError:
                target_id = None
            if target_id is not None:
                async with _lock_for(admin_id, "admins"):
                    bot_module._do_removeadmin(target_id)
        text, markup = _render_admins()
        await _edit(callback, text, markup)

    elif action == "settings":
        text, markup = _render_settings()
        await _edit(callback, text, markup)

    elif action == "logs":
        text, markup = _render_logs()
        await _edit(callback, text, markup)

    elif action == "check":
        _pending_action[admin_id] = "qualitycheck"
        await callback.message.answer("🔍 Tekshirish uchun video yuboring (fayl sifatida emas, video sifatida).")

    else:
        text, markup = await _render_main(bot_)
        await _edit(callback, text, markup)


# --- matn orqali kutilayotgan amallar (kanal ID / admin ID) ----------------------------

async def handle_pending_text(message: Message) -> bool:
    """`True` qaytarsa — matn pending amal sifatida ishlatildi, `bot.py` handle_text
    uni yana URL deb qabul qilib qayta ishlamasin."""
    admin_id = message.from_user.id
    action = _pending_action.get(admin_id)
    if not action:
        return False

    import bot as bot_module

    text = (message.text or "").strip()

    if action == "setchannel":
        del _pending_action[admin_id]
        _, info = await bot_module._do_setchannel(message.bot, text)
        await message.answer(info)
        await _refresh_panel(message.bot, admin_id, "channel")
        return True

    if action == "addadmin":
        del _pending_action[admin_id]
        if not text.lstrip("-").isdigit():
            await message.answer("❌ Raqam yuboring. Qaytadan '➕ Qo'shish' tugmasini bosing.")
            return True
        _, info = bot_module._do_addadmin(int(text))
        await message.answer(info)
        await _refresh_panel(message.bot, admin_id, "admins")
        return True

    return False


# --- "🔍 Faylni tekshir" — admin bitta video yuboradi, quality.check() natijasi ko'rsatiladi

@router.message(F.video)
async def handle_video_for_check(message: Message) -> None:
    if message.from_user.id != config.ADMIN_ID:
        return
    if _pending_action.get(message.from_user.id) != "qualitycheck":
        return
    del _pending_action[message.from_user.id]

    status = await message.answer("⏳ Tekshirilmoqda...")
    path = os.path.join(config.DOWNLOAD_DIR, f"qc_{uuid.uuid4().hex[:8]}.mp4")
    try:
        await message.bot.download(message.video, destination=path)
        ok, reason = quality.check(path, expected_duration=message.video.duration)
        result = "✅ OK" if ok else f"❌ RAD: {reason}"
        await status.edit_text(f"🔍 Natija: {result}")
    except Exception as e:
        logger.exception("sifat tekshiruvida xato")
        await status.edit_text(f"❌ Tekshirishda xatolik: {e}")
    finally:
        if os.path.exists(path):
            os.remove(path)
