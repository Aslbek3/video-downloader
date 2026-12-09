"""Kanalni avtomatik "to'ldirish" (fill) — admin panel orqali boshqariladi.

Tasodifiy manbadan (`random_source`/`downloader`, bot.py'dagi `_pick_random_candidate`
orqali qayta ishlatiladi) video yuklab, sifat darvozasidan (`quality.check`) o'tganini
`config.FILL_CHANNEL_IDS` kanallariga round-robin tarzda joylaydi. Holat (nishon,
qo'yilgan son, ketma-ket xatolar, o'chirilgan kanallar) `fill_state.sqlite3`da
saqlanadi — restartdan keyin hisob yo'qolmaydi, lekin avtomatik davom ETMAYDI
(admin qayta "▶️ Boshlash" bosishi kerak).

Diqqat: bu router BARCHA boshqa routerlardan OLDIN ulanishi shart (`setup()` orqali,
`bot.py`da `main()` ichida `Dispatcher` yaratilgandan keyin) — aks holda `panel.py`dagi
`F.data.startswith("adm:")` umumiy handleri `adm:fill`ni yutib yuboradi.
"""
import asyncio
import logging
import os
import shutil
import sqlite3
from collections import deque
from contextlib import closing
from typing import Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

import config
import downloader
import quality
from logger_setup import log_attempt

logger = logging.getLogger(__name__)

router = Router()

FILL_DB_PATH = os.path.join(config.BASE_DIR, "fill_state.sqlite3")
# Birinchi 720p'da sinaladi; "format topilmadi" kabi yiqilsa (yoki boshqa sabab bilan)
# 480p'ga tushiladi. Ikkisi ham yiqilsa — chaqiruvchi tomon keyingi nomzodga o'tadi.
FILL_QUALITIES = ("720p", "480p")
# Yuklangan fayl shundan katta chiqsa (lekin MAX_FILE_SIZE_MB'dan kichik bo'lishi
# mumkin) — kanalga tezroq/yengilroq tushishi uchun bir marta pastroq sifatga
# tushib qayta yuklanadi.
FILL_SIZE_FALLBACK_MB = 700
# downloader.download() ichida tashqi timeout YO'Q (yt-dlp+aria2c sinxron bloklovchi
# chaqiruv) — tarmoq/server muammosida abadiy osilib qolishi mumkin edi, bu esa
# asyncio.gather orqali IKKI workerni ham to'xtatib, "to'ldirish" orqa fonda butunlay
# qolib ketardi (2026-12-09/10, foydalanuvchi xabari bilan aniqlangan). Shuning uchun
# har bir yuklash shu vaqtdan ko'p davom etsa, osilib qolgan deb hisoblanadi.
FILL_DOWNLOAD_TIMEOUT_SEC = 600
DISK_PAUSE_BYTES = 3 * 1024 ** 3
MAX_CONSECUTIVE_ERRORS = 5
RAD_WINDOW_SIZE = 20
RAD_WINDOW_THRESHOLD = 14

# user_id -> "nishon so'ralmoqda" (faqat ADMIN_ID uchun, "✏️ Boshqa..." bosilgandan keyin).
_pending: dict[int, bool] = {}

_action_locks: dict[str, asyncio.Lock] = {}
_state_lock = asyncio.Lock()

_run_task: Optional[asyncio.Task] = None
_stop_event: Optional[asyncio.Event] = None
_claimed = 0  # joriy ishlab chiqilayotgan (hali posted'ga qo'shilmagan) nishon uchun band qilingan o'rinlar

# oxirgi RAD_WINDOW_SIZE urinishning natijasi (True = rad etildi) — rad foizi
# birdan ko'tarilib ketsa (masalan manba vaqtincha sifatsiz video bera boshlasa)
# nishonga yetguncha behuda urinib o'tirmasdan to'xtash uchun.
_rad_window: deque = deque(maxlen=RAD_WINDOW_SIZE)


def _action_lock(name: str) -> asyncio.Lock:
    if name not in _action_locks:
        _action_locks[name] = asyncio.Lock()
    return _action_locks[name]


def _is_running() -> bool:
    return bool(_run_task and not _run_task.done())


# --- holat (sqlite) -----------------------------------------------------------------

def _db():
    return closing(sqlite3.connect(FILL_DB_PATH))


def _init_db() -> None:
    with _db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS fill_state (
                id INTEGER PRIMARY KEY,
                target INTEGER NOT NULL DEFAULT 0,
                posted INTEGER NOT NULL DEFAULT 0,
                consecutive_errors INTEGER NOT NULL DEFAULT 0,
                channel_idx INTEGER NOT NULL DEFAULT 0,
                disabled_channels TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute("INSERT OR IGNORE INTO fill_state (id) VALUES (1)")
        conn.commit()


_init_db()


def _get_state() -> dict:
    with _db() as conn:
        row = conn.execute(
            "SELECT target, posted, consecutive_errors, channel_idx, disabled_channels "
            "FROM fill_state WHERE id = 1"
        ).fetchone()
    target, posted, errors, idx, disabled = row
    return {
        "target": target,
        "posted": posted,
        "consecutive_errors": errors,
        "channel_idx": idx,
        "disabled_channels": [int(x) for x in disabled.split(",") if x.strip()],
    }


def _set_state(**kwargs) -> None:
    state = _get_state()
    state.update(kwargs)
    disabled_str = ",".join(str(x) for x in state["disabled_channels"])
    with _db() as conn:
        conn.execute(
            "UPDATE fill_state SET target=?, posted=?, consecutive_errors=?, "
            "channel_idx=?, disabled_channels=? WHERE id=1",
            (
                state["target"], state["posted"], state["consecutive_errors"],
                state["channel_idx"], disabled_str,
            ),
        )
        conn.commit()


# --- nomzod tanlash (bot.py'dagi mantiqni qayta ishlatadi, aylanma importdan qochish
# uchun funksiya ichida lazy import — xuddi panel.py'dagi andoza) ----------------------

async def _pick_candidate() -> Optional[tuple[str, dict]]:
    import bot as bot_module
    return await bot_module._pick_random_candidate()


# --- kanal round-robin ---------------------------------------------------------------

async def _next_channel() -> Optional[int]:
    async with _state_lock:
        state = _get_state()
        enabled = [c for c in config.FILL_CHANNEL_IDS if c not in state["disabled_channels"]]
        if not enabled:
            return None
        idx = state["channel_idx"] % len(enabled)
        channel_id = enabled[idx]
        _set_state(channel_idx=(idx + 1) % len(enabled))
        return channel_id


async def _notify_admin_all_channels_disabled(bot: Bot) -> None:
    try:
        await bot.send_message(
            config.ADMIN_ID,
            "🚫 Barcha FILL kanallari ishlamay qoldi (hammasi o'chirildi), to'ldirish to'xtatildi.",
        )
    except Exception:
        pass


# --- disk / xato hisobi ---------------------------------------------------------------

async def _wait_for_disk(stop_event: asyncio.Event) -> None:
    while shutil.disk_usage(config.DOWNLOAD_DIR).free < DISK_PAUSE_BYTES:
        if stop_event.is_set():
            return
        logger.warning("fill: disk joyi kam (<3GB), pauza")
        await asyncio.sleep(30)


async def _bump_error(stop_event: asyncio.Event, reason: str) -> None:
    async with _state_lock:
        state = _get_state()
        errors = state["consecutive_errors"] + 1
        _set_state(consecutive_errors=errors)
    logger.warning("fill: ketma-ket xato (%s/%s): %s", errors, MAX_CONSECUTIVE_ERRORS, reason)
    if errors >= MAX_CONSECUTIVE_ERRORS:
        stop_event.set()


async def _record_rad_outcome(bot: Bot, stop_event: asyncio.Event, is_rad: bool) -> None:
    """Oxirgi RAD_WINDOW_SIZE urinishning necha foizi sifat/hajm bo'yicha rad etilganini
    kuzatadi — tizim xatosi emas, manbaning o'zi sifatsiz bo'lib qolgan holatni ushlaydi."""
    trigger = False
    async with _state_lock:
        _rad_window.append(is_rad)
        if len(_rad_window) >= RAD_WINDOW_SIZE and sum(_rad_window) >= RAD_WINDOW_THRESHOLD:
            trigger = True
            _rad_window.clear()
    if not trigger:
        return
    stop_event.set()
    logger.warning(
        "fill: rad foizi yuqori (oxirgi %s urinishdan %s+ rad), to'xtatildi",
        RAD_WINDOW_SIZE, RAD_WINDOW_THRESHOLD,
    )
    try:
        await bot.send_message(
            config.ADMIN_ID,
            f"⚠️ Rad foizi yuqori (oxirgi {RAD_WINDOW_SIZE} urinishdan "
            f"{RAD_WINDOW_THRESHOLD}+ rad etildi), to'ldirish to'xtatildi.",
        )
    except Exception:
        pass


# --- yuklab olish (sifat zanjiri bo'yicha, FILL_QUALITIES tartibida) -------------------

async def _download_with_fallback(url: str) -> tuple["downloader.DownloadResult", str]:
    """`FILL_QUALITIES` tartibida sinaydi — birinchisi (720p) yiqilsa (format
    topilmadi va h.k.) keyingisiga (480p) tushadi. Hammasi yiqilsa, oxirgi xatoni
    qayta tashlaydi (chaqiruvchi uni DownloadError sifatida ushlab, keyingi
    nomzodga o'tadi)."""
    last_exc: Optional[downloader.DownloadError] = None
    for quality_name in FILL_QUALITIES:
        try:
            result = await asyncio.wait_for(
                downloader.download(url, quality_name), timeout=FILL_DOWNLOAD_TIMEOUT_SEC
            )
            return result, quality_name
        except downloader.DownloadError as e:
            last_exc = e
            continue
        except asyncio.TimeoutError:
            last_exc = downloader.DownloadError(
                f"Yuklash {FILL_DOWNLOAD_TIMEOUT_SEC}s'dan uzoq davom etdi (osilib qolgan deb hisoblandi)."
            )
            continue
    raise last_exc


# --- Telegram'ga joylash (flood-control uchun qayta urinish) --------------------------

async def _send_with_retry(
    bot: Bot, channel_id: int, video_path: str, caption: str,
    duration: Optional[int], width: Optional[int], height: Optional[int],
    thumb_path: Optional[str],
) -> None:
    # duration/width/height/thumbnail berilmasa, ffmpeg merge qilgan video+audio
    # faylda Telegram ularni o'zi aniqlab bo'lguncha "qora ekran + 00:00" ko'rsatadi
    # (CLAUDE.md'dagi "qora ekran" muammosi — downloader.py'dagi +faststart yolgiz
    # kifoya qilmaydi, bu metadata ham kerak; fill.py yozilganda bu unutilgan edi).
    thumb_file = FSInputFile(thumb_path) if thumb_path else None
    attempt = 0
    while True:
        attempt += 1
        try:
            await bot.send_video(
                channel_id, FSInputFile(video_path), caption=caption, supports_streaming=True,
                duration=duration, width=width, height=height, thumbnail=thumb_file,
            )
            return
        except TelegramRetryAfter as e:
            if attempt >= 3:
                raise
            await asyncio.sleep(e.retry_after)


# --- asosiy ishlov (bitta nomzod: yuklash -> sifat -> post) ---------------------------

async def _process_one(bot: Bot, stop_event: asyncio.Event) -> None:
    await _wait_for_disk(stop_event)
    if stop_event.is_set():
        return

    url: Optional[str] = None
    video_path: Optional[str] = None
    thumb_path: Optional[str] = None
    used_quality = FILL_QUALITIES[0]
    try:
        # _pick_candidate() ham shu try ichida — bot_module importi/tanlash jarayonida
        # kutilmagan xato chiqsa ham worker butunlay o'lib qolmasin (quyidagi umumiy
        # `except Exception` ushlab, keyingi urinishga o'tadi).
        candidate = await _pick_candidate()
        if not candidate:
            await _bump_error(stop_event, "nomzod topilmadi")
            return

        url, info = candidate
        result, used_quality = await _download_with_fallback(url)
        video_path = result.path
        thumb_path = result.thumbnail

        size_mb = os.path.getsize(video_path) / (1024 * 1024)
        if size_mb > FILL_SIZE_FALLBACK_MB:
            next_idx = FILL_QUALITIES.index(used_quality) + 1
            if next_idx < len(FILL_QUALITIES):
                lower_quality = FILL_QUALITIES[next_idx]
                try:
                    retry_result = await asyncio.wait_for(
                        downloader.download(url, lower_quality), timeout=FILL_DOWNLOAD_TIMEOUT_SEC
                    )
                except (downloader.DownloadError, asyncio.TimeoutError):
                    retry_result = None
                if retry_result is not None:
                    if os.path.exists(video_path):
                        os.remove(video_path)
                    if thumb_path and os.path.exists(thumb_path):
                        os.remove(thumb_path)
                    result = retry_result
                    video_path = result.path
                    thumb_path = result.thumbnail
                    used_quality = lower_quality
                    size_mb = os.path.getsize(video_path) / (1024 * 1024)

        if size_mb > config.MAX_FILE_SIZE_MB:
            log_attempt(config.ADMIN_ID, url, used_quality, f"rad etildi: {size_mb:.0f}MB > limit")
            await _record_rad_outcome(bot, stop_event, True)
            return

        ok, reason = await asyncio.get_running_loop().run_in_executor(
            None, quality.check, video_path, result.duration
        )
        if not ok:
            log_attempt(config.ADMIN_ID, url, used_quality, f"rad etildi: {reason}")
            await _record_rad_outcome(bot, stop_event, True)
            return

        channel_id = await _next_channel()
        if channel_id is None:
            await _notify_admin_all_channels_disabled(bot)
            stop_event.set()
            return

        title = (info.get("title") or "")[:150]
        caption = f"{title}\n#{result.height}p" if result.height else title
        try:
            await _send_with_retry(
                bot, channel_id, video_path, caption,
                result.duration, result.width, result.height, thumb_path,
            )
        except Exception as e:
            async with _state_lock:
                state = _get_state()
                disabled = set(state["disabled_channels"])
                disabled.add(channel_id)
                _set_state(disabled_channels=sorted(disabled))
            log_attempt(config.ADMIN_ID, url, used_quality, f"kanalga post xato ({channel_id}): {e}")
            await _bump_error(stop_event, str(e))
            return

        async with _state_lock:
            state = _get_state()
            _set_state(posted=state["posted"] + 1, consecutive_errors=0)
        log_attempt(config.ADMIN_ID, url, used_quality, "to'ldirish: joylandi")
        await _record_rad_outcome(bot, stop_event, False)

    except downloader.DownloadError as e:
        log_attempt(config.ADMIN_ID, url or "-", used_quality, f"xatolik: {e}")
        await _bump_error(stop_event, str(e))
    except Exception:
        logger.exception("fill: kutilmagan xatolik")
        await _bump_error(stop_event, "kutilmagan")
    finally:
        if video_path and os.path.exists(video_path):
            os.remove(video_path)
        if thumb_path and os.path.exists(thumb_path):
            os.remove(thumb_path)


async def _worker(bot: Bot, stop_event: asyncio.Event) -> None:
    global _claimed
    while not stop_event.is_set():
        async with _state_lock:
            state = _get_state()
            if state["posted"] + _claimed >= state["target"]:
                stop_event.set()
                break
            _claimed += 1
        try:
            await _process_one(bot, stop_event)
        finally:
            async with _state_lock:
                _claimed -= 1


# --- sinov (3 ta, post qilmasdan) ------------------------------------------------------

async def _run_test(bot: Bot) -> None:
    ok = rej = err = 0
    for _ in range(3):
        candidate = await _pick_candidate()
        if not candidate:
            err += 1
            log_attempt(config.ADMIN_ID, "-", "-", "sinov: nomzod topilmadi")
            continue
        url, _info = candidate
        video_path: Optional[str] = None
        thumb_path: Optional[str] = None
        try:
            result, used_quality = await _download_with_fallback(url)
            video_path = result.path
            thumb_path = result.thumbnail
            is_ok, reason = await asyncio.get_running_loop().run_in_executor(
                None, quality.check, video_path, result.duration
            )
            if is_ok:
                ok += 1
                log_attempt(config.ADMIN_ID, url, used_quality, "sinov: OK")
            else:
                rej += 1
                log_attempt(config.ADMIN_ID, url, used_quality, f"sinov: rad ({reason})")
        except downloader.DownloadError as e:
            err += 1
            log_attempt(config.ADMIN_ID, url, FILL_QUALITIES[0], f"sinov: xatolik ({e})")
        finally:
            if video_path and os.path.exists(video_path):
                os.remove(video_path)
            if thumb_path and os.path.exists(thumb_path):
                os.remove(thumb_path)

    try:
        await bot.send_message(config.ADMIN_ID, f"🧪 Sinov tugadi: {ok} OK, {rej} rad, {err} xato.")
    except Exception:
        pass


# --- ishga tushirish (haqiqiy to'ldirish yoki sinov) -----------------------------------

async def _run(bot: Bot, dry: bool = False) -> None:
    global _stop_event, _claimed
    stop_event = asyncio.Event()
    _stop_event = stop_event

    if dry:
        await _run_test(bot)
        return

    _claimed = 0
    _rad_window.clear()
    cancelled = False
    try:
        # 2026-12-10 (foydalanuvchi so'rovi): ilgari qattiq 2 ta worker edi — VPS
        # yuklamasini kamaytirish uchun endi bot.py'dagi bitta sozlama
        # (config.MAX_CONCURRENT_DOWNLOADS, standart 1) bilan boshqariladi.
        workers = [_worker(bot, stop_event) for _ in range(config.MAX_CONCURRENT_DOWNLOADS)]
        await asyncio.gather(*workers)
    except asyncio.CancelledError:
        # Bot qayta ishga tushirilsa/yangilansa (pm2 restart) joriy to'ldirish ham
        # shu bilan to'xtaydi — bu holatni oddiy "tugadi"dan ajratib ko'rsatamiz,
        # aks holda 0 ta qo'yilgan bo'lsa ham "tugadi" deb chalkash xabar ketadi.
        cancelled = True
        raise
    finally:
        state = _get_state()
        title = (
            "⚠️ <b>To'ldirish TO'XTATILDI</b> (bot qayta ishga tushirildi — nishon/hisob saqlangan)"
            if cancelled else
            "📦 <b>To'ldirish tugadi</b>"
        )
        try:
            await bot.send_message(
                config.ADMIN_ID,
                f"{title}\n"
                f"Nishon: {state['target']}, qo'yildi: {state['posted']}\n"
                f"Ketma-ket xato: {state['consecutive_errors']}",
                parse_mode="HTML",
            )
        except Exception:
            pass


async def _guarded_test(bot: Bot, lock: asyncio.Lock) -> None:
    async with lock:
        await _run(bot, dry=True)


# --- ekran -----------------------------------------------------------------------------

def _render_screen() -> tuple[str, InlineKeyboardMarkup]:
    state = _get_state()
    running = _is_running()
    enabled_count = len([c for c in config.FILL_CHANNEL_IDS if c not in state["disabled_channels"]])
    total_channels = len(config.FILL_CHANNEL_IDS)
    status = "🟢 ishlayapti" if running else "⚪️ to'xtagan"

    text = (
        "▶️ <b>Kanalni to'ldirish</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"Holat: {status}\n"
        f"Nishon: {state['target']}, qo'yildi: {state['posted']}\n"
        f"Ketma-ket xato: {state['consecutive_errors']}/{MAX_CONSECUTIVE_ERRORS}\n"
        f"Kanallar: {enabled_count}/{total_channels} faol\n"
        "━━━━━━━━━━━━━━━━"
    )

    start_stop_btn = (
        InlineKeyboardButton(text="⏹ To'xtatish", callback_data="fill:stop")
        if running else
        InlineKeyboardButton(text="▶️ Boshlash", callback_data="fill:start")
    )

    buttons = [
        [
            InlineKeyboardButton(text="50", callback_data="fill:set:50"),
            InlineKeyboardButton(text="100", callback_data="fill:set:100"),
            InlineKeyboardButton(text="250", callback_data="fill:set:250"),
            InlineKeyboardButton(text="500", callback_data="fill:set:500"),
        ],
        [InlineKeyboardButton(text="✏️ Boshqa...", callback_data="fill:custom")],
        [start_stop_btn],
        [
            InlineKeyboardButton(text="🧪 Sinov", callback_data="fill:test"),
            InlineKeyboardButton(text="🔄 Hisobni noldan", callback_data="fill:reset"),
        ],
        [InlineKeyboardButton(text="‹ Orqaga", callback_data="adm:main")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


async def _render_and_edit(cb: CallbackQuery) -> None:
    text, markup = _render_screen()
    try:
        await cb.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
    except TelegramBadRequest as e:
        # "message is not modified" — ekran mazmuni o'zgarmagan bo'lsa Telegram
        # shunday javob beradi, bu xato emas, loglanmasligi kerak.
        if "message is not modified" not in str(e):
            logger.exception("fill ekranini tahrirlashda xato")
    except Exception:
        logger.exception("fill ekranini tahrirlashda xato")


# --- callback handlerlar ---------------------------------------------------------------

@router.callback_query(F.data == "adm:fill")
async def cb_open(cb: CallbackQuery) -> None:
    if cb.from_user.id != config.ADMIN_ID:
        await cb.answer("Ruxsat yo'q", show_alert=True)
        return
    await cb.answer()
    logger.info("fill: admin %s panelni ochdi", cb.from_user.id)
    await _render_and_edit(cb)


@router.callback_query(F.data.startswith("fill:set:"))
async def cb_set(cb: CallbackQuery) -> None:
    if cb.from_user.id != config.ADMIN_ID:
        await cb.answer("Ruxsat yo'q", show_alert=True)
        return
    if _is_running():
        await cb.answer("Avval to'xtating", show_alert=True)
        return
    amount = int(cb.data.split(":")[2])
    _set_state(target=amount, posted=0, consecutive_errors=0)
    await cb.answer(f"Nishon: {amount}")
    await _render_and_edit(cb)


@router.callback_query(F.data == "fill:custom")
async def cb_custom(cb: CallbackQuery) -> None:
    if cb.from_user.id != config.ADMIN_ID:
        await cb.answer("Ruxsat yo'q", show_alert=True)
        return
    if _is_running():
        await cb.answer("Avval to'xtating", show_alert=True)
        return
    await cb.answer()
    _pending[cb.from_user.id] = True
    await cb.message.answer("✏️ Nechta video to'ldirilsin? Raqam yuboring.")


@router.callback_query(F.data == "fill:start")
async def cb_start(cb: CallbackQuery) -> None:
    if cb.from_user.id != config.ADMIN_ID:
        await cb.answer("Ruxsat yo'q", show_alert=True)
        return
    lock = _action_lock("start")
    if lock.locked():
        await cb.answer()
        return
    async with lock:
        await cb.answer()
        global _run_task
        if _is_running():
            await cb.message.answer("⏳ Allaqachon ishlayapti.")
            return
        state = _get_state()
        if state["target"] <= state["posted"]:
            await cb.message.answer("❗ Avval nishon tanlang (50/100/250/500 yoki ✏️ Boshqa).")
            return
        if not config.FILL_CHANNEL_IDS:
            await cb.message.answer("❗ FILL_CHANNEL_IDS .env'da sozlanmagan.")
            return
        _set_state(consecutive_errors=0)
        _run_task = asyncio.create_task(_run(cb.bot, dry=False))
    await _render_and_edit(cb)


@router.callback_query(F.data == "fill:stop")
async def cb_stop(cb: CallbackQuery) -> None:
    if cb.from_user.id != config.ADMIN_ID:
        await cb.answer("Ruxsat yo'q", show_alert=True)
        return
    await cb.answer()
    if _stop_event and not _stop_event.is_set() and _is_running():
        _stop_event.set()
        await cb.message.answer("⏹ To'xtatish so'raldi, joriy yuklash tugagach to'xtaydi.")
    else:
        await cb.message.answer("Hozir ishlamayapti.")
    await _render_and_edit(cb)


@router.callback_query(F.data == "fill:test")
async def cb_test(cb: CallbackQuery) -> None:
    if cb.from_user.id != config.ADMIN_ID:
        await cb.answer("Ruxsat yo'q", show_alert=True)
        return
    lock = _action_lock("test")
    if lock.locked():
        await cb.answer("Sinov allaqachon ishlayapti", show_alert=True)
        return
    await cb.answer("🧪 Sinov boshlandi...")
    asyncio.create_task(_guarded_test(cb.bot, lock))


@router.callback_query(F.data == "fill:reset")
async def cb_reset(cb: CallbackQuery) -> None:
    if cb.from_user.id != config.ADMIN_ID:
        await cb.answer("Ruxsat yo'q", show_alert=True)
        return
    if _is_running():
        await cb.answer("Avval to'xtating", show_alert=True)
        return
    _set_state(target=0, posted=0, consecutive_errors=0, disabled_channels=[], channel_idx=0)
    await cb.answer("✅ Hisob tozalandi")
    await _render_and_edit(cb)


# --- matn orqali kutilayotgan nishon qiymati --------------------------------------------

async def handle_pending_text(message: Message) -> bool:
    admin_id = message.from_user.id
    if admin_id != config.ADMIN_ID or admin_id not in _pending:
        return False
    del _pending[admin_id]
    text = (message.text or "").strip()
    if not text.isdigit() or int(text) <= 0:
        await message.answer("❌ Musbat butun son yuboring. Qaytadan '✏️ Boshqa...' tugmasini bosing.")
        return True
    amount = int(text)
    _set_state(target=amount, posted=0, consecutive_errors=0)
    await message.answer(f"✅ Nishon: {amount}")
    return True


def setup(dp: Dispatcher) -> None:
    dp.include_router(router)
