import asyncio
import logging
import os
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

import yt_dlp
from yt_dlp.networking.impersonate import ImpersonateTarget

import config

logger = logging.getLogger(__name__)

ARIA2C_AVAILABLE = shutil.which("aria2c") is not None
if not ARIA2C_AVAILABLE:
    logger.warning("aria2c topilmadi — ko'p-ulanishli yuklash o'chirilgan, bitta ulanishga qaytiladi")

ProgressCallback = Callable[[int], Awaitable[None]]


@dataclass
class DownloadResult:
    path: str
    duration: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    thumbnail: Optional[str] = None

# Sifat tanlovlari uchun format selektorlari. h264/aac (avc1/m4a) ustuvor —
# Telegram bilan mos, ko'p hollarda qayta kodlashsiz (remux) ishlaydi.
QUALITY_FORMATS = {
    "720p": (
        "bestvideo[height<=720][vcodec^=avc1]+bestaudio[ext=m4a]"
        "/best[height<=720][ext=mp4]/best[height<=720]"
    ),
    "480p": (
        "bestvideo[height<=480][vcodec^=avc1]+bestaudio[ext=m4a]"
        "/best[height<=480][ext=mp4]/best[height<=480]"
    ),
    "360p": (
        "bestvideo[height<=360][vcodec^=avc1]+bestaudio[ext=m4a]"
        "/best[height<=360][ext=mp4]/best[height<=360]"
    ),
}


class DownloadError(Exception):
    """Foydalanuvchiga ko'rsatiladigan, tushunarli sabab bilan xatolik."""


class DownloadAborted(DownloadError):
    """Hajm cheklovi/admin qarori sababli bekor qilindi — chaqiruvchi tomon
    (size_check_cb) foydalanuvchiga xabarni allaqachon o'zi yuborgan, shuning
    uchun bu yerda qo'shimcha umumiy xatolik matni ko'rsatilmasligi kerak."""


def _classify_error(exc: Exception) -> str:
    msg = str(exc).lower()
    if "unsupported url" in msg or "no video formats" in msg:
        return "Bu havola qo'llab-quvvatlanmaydi."
    if "restricted in your location" in msg or ("access" in msg and "location" in msg):
        return "Server joylashgan mintaqadan login/kirish bloklangan (login/parolga bog'liq emas)."
    if "unable to login" in msg:
        return "Login muvaffaqiyatsiz — login/parol noto'g'ri yoki sayt qo'shimcha tekshiruv (captcha/2FA) talab qilmoqda."
    if "private" in msg or "login" in msg or "cookies" in msg or "sign in" in msg:
        return "Bu kontent maxfiy yoki login talab qiladi — ochiq (public) havola yuboring."
    if "unavailable" in msg or "not available" in msg or "removed" in msg:
        return "Video mavjud emas yoki o'chirilgan."
    if "geo" in msg and ("restrict" in msg or "block" in msg):
        return "Bu kontent server joylashgan mintaqada bloklangan."
    if "429" in msg or "too many requests" in msg:
        return "Manba juda ko'p so'rovdan band bo'lib qoldi, birozdan keyin qayta urinib ko'ring."
    return "Yuklab olishda xatolik yuz berdi."


def _base_opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        # Ko'p saytlar (Cloudflare va boshqa anti-bot himoyasi) so'rovni brauzer TLS
        # fingerprinti bilan kelmasa 403 qaytaradi — curl_cffi orqali barcha so'rovlarni
        # brauzer sifatida yuboradi. Bo'sh string emas ImpersonateTarget() kerak — yt-dlp
        # ichida `if impersonate_target := ...` bo'sh stringni falsy deb o'tkazib yuboradi.
        "impersonate": ImpersonateTarget(),
    }
    # cookies.txt (brauzerda qo'lda login qilingan haqiqiy sessiya) — extractor login
    # sahifasini shu cookie bilan ochadi, allaqachon login bo'lgan bo'lsa (`is_logged()`)
    # username/password'ga umuman ehtiyoj qolmaydi, captcha ham chiqmaydi. username/password
    # ni HAM birga berish kerak (faqat shuni o'qiydigan extractorlar uchun, masalan
    # Pornhub — `_get_login_info`) — cookie eskirgan/yetarli bo'lmasa, extractor shu
    # ma'lumotlar bilan qayta login (POST) qilishga urinadi, endi Cloudflare cookie
    # kontekstida bo'lgani uchun avvalgidek bloklanmasligi mumkin.
    if os.path.exists(config.COOKIES_FILE):
        opts["cookiefile"] = config.COOKIES_FILE
    if config.PORNHUB_USERNAME and config.PORNHUB_PASSWORD:
        opts["username"] = config.PORNHUB_USERNAME
        opts["password"] = config.PORNHUB_PASSWORD
    return opts


async def extract_info(url: str) -> dict:
    """Yuklamasdan turib video haqida ma'lumot (sarlavha, live holati) oladi."""
    loop = asyncio.get_running_loop()

    def _extract():
        with yt_dlp.YoutubeDL({**_base_opts(), "skip_download": True}) as ydl:
            return ydl.extract_info(url, download=False)

    try:
        info = await loop.run_in_executor(None, _extract)
    except yt_dlp.utils.DownloadError as e:
        raise DownloadError(_classify_error(e)) from e
    if info is None:
        # yt-dlp xato tashlamasdan None qaytarishi mumkin bo'lgan holatlar bor —
        # chaqiruvchilar (bot.py, fill.py) is_live(info) kabi joylarda info.get(...)
        # chaqiradi, None bo'lsa AttributeError bilan yiqilib, foydalanuvchiga
        # javobsiz qolardi (2026-12-08, pm2 loglarida tasdiqlandi).
        raise DownloadError("Video haqida ma'lumot olib bo'lmadi.")
    return info


def is_live(info: dict) -> bool:
    return bool(info.get("is_live")) or info.get("live_status") in ("is_live", "is_upcoming")


SizeCheckCallback = Callable[[int], Awaitable[bool]]


async def download(
    url: str,
    quality: str,
    progress_cb: Optional[ProgressCallback] = None,
    size_check_cb: Optional[SizeCheckCallback] = None,
) -> DownloadResult:
    """Videoni diskka yuklaydi, fayl yo'li va metadatani qaytaradi."""
    loop = asyncio.get_running_loop()
    out_tmpl = os.path.join(config.DOWNLOAD_DIR, f"{uuid.uuid4().hex[:10]}.%(ext)s")
    last_report = {"t": 0.0}
    size_checked = {"done": False}

    def _progress_hook(d: dict) -> None:
        if d.get("status") != "downloading":
            return
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0

        # Hajm ma'lum bo'lishi bilan (odatda birinchi chunk'da, Content-Length'dan) —
        # fayl to'liq yuklanishini kutmasdan tekshiramiz, shunda limitdan oshgan
        # yuklab olishlar tarmoq/vaqtni behuda sarflamasdan darhol to'xtatiladi.
        if size_check_cb and not size_checked["done"] and total:
            size_checked["done"] = True
            try:
                ok = asyncio.run_coroutine_threadsafe(
                    size_check_cb(total), loop
                ).result(timeout=config.ADMIN_APPROVAL_TIMEOUT_SEC + 15)
            except Exception:
                logger.exception("size_check_cb kutilmagan xatolik")
                ok = False
            if not ok:
                raise yt_dlp.utils.DownloadCancelled("Hajm cheklovi sababli bekor qilindi.")

        if not progress_cb:
            return
        now = time.monotonic()
        # 2s edi -> 5s'ga oshirildi (2026-08-10): video-downloader-2 progress-status'ni
        # to'g'ridan-to'g'ri MAQSAD KANALGA yozadi (STORAGE_CHANNEL_ID bo'sh bo'lgani
        # uchun) — kanallar uchun Telegram'ning edit_message_text flood-control chegarasi
        # xususiy chatlardagidan ancha qattiqroq, 2s intervalda uzoq yuklab olishlarda
        # "Flood control exceeded" xatosiga olib kelgan (pastdagi bot.py'dagi try/except
        # qo'shimcha himoya, lekin bu yerdagi kamroq chastota asosiy oldini olish).
        if now - last_report["t"] < 5:
            return
        last_report["t"] = now
        pct = int(d.get("downloaded_bytes", 0) / total * 100) if total else 0
        try:
            asyncio.run_coroutine_threadsafe(progress_cb(pct), loop)
        except Exception:
            pass

    opts = {
        **_base_opts(),
        "format": QUALITY_FORMATS.get(quality, QUALITY_FORMATS["360p"]),
        "outtmpl": out_tmpl,
        "merge_output_format": "mp4",
        # video+audio merge qilinganda ffmpeg standart holda moov atom'ni fayl oxiriga
        # qo'yadi ("faststart" emas) — Telegram bunday videoni to'liq qayta ishlanmaguncha
        # qora ekran va 00:00 davomiylik bilan ko'rsatadi. +faststart moov'ni boshiga ko'chiradi.
        "postprocessor_args": {"Merger": ["-movflags", "+faststart"]},
        "progress_hooks": [_progress_hook],
    }
    if ARIA2C_AVAILABLE:
        # Ko'p saytlar (masalan NoodleMagazine) yuklab olish tezligini BITTA TCP
        # ulanishga cheklaydi (2026-12-07 tasdiqlandi: -x1 ~370KB/s, -x16 ~8.6MB/s,
        # fayl bayt-baytiga bir xil — demak IP-darajasida emas, ulanish-darajasida).
        # aria2c orqali 16 parallel ulanish bilan shu cheklovni chetlab o'tamiz.
        opts["external_downloader"] = "aria2c"
        opts["external_downloader_args"] = {
            "aria2c": ["-x", "16", "-s", "16", "-k", "1M", "--min-split-size=1M"]
        }

    def _download() -> tuple[str, dict]:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            return ydl.prepare_filename(info), info

    try:
        raw_path, info = await loop.run_in_executor(None, _download)
    except yt_dlp.utils.DownloadCancelled as e:
        raise DownloadAborted(str(e)) from e
    except yt_dlp.utils.DownloadError as e:
        raise DownloadError(_classify_error(e)) from e

    path = _resolve_output_path(raw_path)
    duration = info.get("duration")
    thumbnail = await loop.run_in_executor(None, _generate_thumbnail, path, duration)
    return DownloadResult(
        path=path,
        duration=duration,
        width=info.get("width"),
        height=info.get("height"),
        thumbnail=thumbnail,
    )


def _generate_thumbnail(video_path: str, duration: Optional[int]) -> Optional[str]:
    """Videoning boshidagi qora/fade-in kadrga tushib qolmaslik uchun biroz ichkariroqdan
    (davomiylikning ~10%, lekin 1-5s oralig'ida) bitta JPEG kadr oladi (Telegram preview uchun)."""
    offset = 1.0
    if duration:
        offset = min(5.0, max(1.0, duration * 0.1))
    thumb_path = f"{os.path.splitext(video_path)[0]}_thumb.jpg"
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-ss", str(offset), "-i", video_path,
                "-frames:v", "1", "-vf", "scale=320:-2", thumb_path,
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=True,
        )
        return thumb_path if os.path.exists(thumb_path) else None
    except Exception:
        logger.warning("thumbnail generatsiya qilinmadi: %s", video_path)
        return None


def _resolve_output_path(raw_path: str) -> str:
    """Merge postprocessor kengaytmani mp4'ga o'zgartirgan bo'lishi mumkin — haqiqiy faylni topadi."""
    if os.path.exists(raw_path):
        return raw_path
    candidate = f"{os.path.splitext(raw_path)[0]}.mp4"
    if os.path.exists(candidate):
        return candidate
    raise DownloadError("Yuklab olingan fayl topilmadi.")
