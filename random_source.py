import logging
import random
import re

from curl_cffi import requests as curl_requests

import cache_db

logger = logging.getLogger(__name__)

_TIMEOUT = 20

# Foydalanuvchi so'ragan cheklov (2026-08-10): /random hech qachon shu mavzudagi
# tag/kategoriya sahifalaridan video tanlamasin. bot.py'dagi `_is_excluded_content`
# yakuniy (title/categories/tags/URL asosidagi) himoya — bu yerdagi filtr esa shunday
# tag sahifalarini umuman so'ramaslik uchun (chiqindi so'rovlarni kamaytiradi va
# NoodleMagazine'dagi ID-only watch URL'lar uchun qo'shimcha himoya beradi, chunki u
# yerda slug so'zi ko'rinmaydi).
_EXCLUDED_TAG_RE = re.compile(
    r"gay|shemale|trans(?:gender|sexual)?|twink|femboy|crossdress|ladyboy|bareback",
    re.IGNORECASE,
)


# --- NoodleMagazine -----------------------------------------------------------------

_NOODLE_BASE = "https://adult.noodlemagazine.com"

# Har bir noodlemagazine watch ID "-manba_id_video_id" ko'rinishida (masalan
# "-208362821_456240490") — shu shaklga qat'iy mos kelmasa rad etiladi, aks holda
# sahifadagi tasodifiy raqamli satrlar (JS/statistika) soxta ID sifatida ilinib qolib,
# keyinchalik "404 topilmadi" xatosiga olib keladi (test paytida shunday holat chiqqan).
_NOODLE_WATCH_ID_RE = re.compile(r"watch/(-?\d+_\d+)")
_NOODLE_TAG_RE = re.compile(r'href="/video/([^"?]+)"')

# Login talab qilmaydigan umumiy ro'yxat sahifalari — faqat mavzu sahifalari (pastga qarang)
# biror sababga ko'ra bo'sh qaytsa zaxira sifatida ishlatiladi. Bu yerda "qisqa video"
# filtri yo'q, shuning uchun keyinchalik davomiylik bo'yicha ancha ko'proq rad etiladi.
_NOODLE_FALLBACK_PATHS = [
    "/",
    "/new-video",
    "/new-video?range=week",
    "/new-video?range=explore",
]


def _noodle_url_for(video_id: str) -> str:
    return f"{_NOODLE_BASE}/watch/{video_id}"


def _noodle_trending_tags() -> list[str]:
    """Bosh sahifadagi 'ommabop qidiruvlar' bo'limidan mavzu (tag) nomlarini oladi —
    bular /video/{tag}?len=short orqali qisqa video filtri ishlaydigan sahifalarga olib boradi."""
    try:
        resp = curl_requests.get(_NOODLE_BASE, impersonate="chrome", timeout=_TIMEOUT)
        tags = dict.fromkeys(_NOODLE_TAG_RE.findall(resp.text))
        return [t for t in tags if not _EXCLUDED_TAG_RE.search(t)]
    except Exception:
        logger.warning("noodlemagazine mavzular ro'yxatini olib bo'lmadi")
        return []


def _noodle_short_ids(sample_size: int = 5) -> set[str]:
    """Bir nechta tasodifiy mavzu sahifasini `len=short` filtri bilan o'qib, 30 daqiqadan
    qisqa bo'lish ehtimoli yuqori bo'lgan video ID'larini yig'adi."""
    tags = _noodle_trending_tags()
    if not tags:
        return set()

    ids: set[str] = set()
    for tag in random.sample(tags, min(sample_size, len(tags))):
        try:
            resp = curl_requests.get(f"{_NOODLE_BASE}/video/{tag}?len=short", impersonate="chrome", timeout=_TIMEOUT)
            ids |= set(_NOODLE_WATCH_ID_RE.findall(resp.text))
        except Exception:
            logger.warning("noodlemagazine mavzu sahifasini olib bo'lmadi: %s", tag)
    return ids


def _noodle_fallback_ids() -> set[str]:
    ids: set[str] = set()
    for path in _NOODLE_FALLBACK_PATHS:
        try:
            resp = curl_requests.get(f"{_NOODLE_BASE}{path}", impersonate="chrome", timeout=_TIMEOUT)
            ids |= set(_NOODLE_WATCH_ID_RE.findall(resp.text))
        except Exception:
            logger.warning("noodlemagazine ro'yxat sahifasini olib bo'lmadi: %s", path)
    return ids


def _noodle_urls() -> set[str]:
    ids = _noodle_short_ids()
    if not ids:
        ids = _noodle_fallback_ids()
    return {_noodle_url_for(vid) for vid in ids}


# --- XHamster -------------------------------------------------------------------------

_XHAMSTER_RE = re.compile(r'href="(https://xhamster\.com/videos/[a-zA-Z0-9%_.-]+)"')


def _xhamster_urls() -> set[str]:
    try:
        resp = curl_requests.get("https://xhamster.com/", impersonate="chrome", timeout=_TIMEOUT)
        urls = set(_XHAMSTER_RE.findall(resp.text))
        return {u for u in urls if not _EXCLUDED_TAG_RE.search(u)}
    except Exception:
        logger.warning("xhamster bosh sahifasini olib bo'lmadi")
        return set()


# --- TNAFlix --------------------------------------------------------------------------

_TNAFLIX_RE = re.compile(r'href="(https://www\.tnaflix\.com/[^"]+/video\d+)"')


def _tnaflix_urls() -> set[str]:
    try:
        resp = curl_requests.get("https://www.tnaflix.com/", impersonate="chrome", timeout=_TIMEOUT)
        urls = set(_TNAFLIX_RE.findall(resp.text))
        return {u for u in urls if not _EXCLUDED_TAG_RE.search(u)}
    except Exception:
        logger.warning("tnaflix bosh sahifasini olib bo'lmadi")
        return set()


# --- ThisVid --------------------------------------------------------------------------

_THISVID_RE = re.compile(r'href="https://thisvid\.com/videos/([a-zA-Z0-9-]+)/"')


def _thisvid_urls() -> set[str]:
    try:
        resp = curl_requests.get("https://thisvid.com/", impersonate="chrome", timeout=_TIMEOUT)
        return {f"https://thisvid.com/videos/{slug}/" for slug in set(_THISVID_RE.findall(resp.text))}
    except Exception:
        logger.warning("thisvid bosh sahifasini olib bo'lmadi")
        return set()


# Sinovdan o'tkazilgan (2026-08-03), lekin quyidagi sabablarga ko'ra /random
# rotatsiyasiga QO'SHILMAGAN saytlar — CLAUDE.md'da ham hujjatlashtirilgan:
# - XVideos: bosh sahifadagi har qanday video havolasi yt-dlp'da barqaror ravishda
#   "No video formats found!" beradi (bir nechta har xil havola bilan qayta-qayta
#   tekshirildi) — bu faqat /random emas, umuman xvideos havolalariga tegishli muammo.
# - DrTuber: yt-dlp extractori har doim `TypeError: list indices must be integers or
#   slices, not str` bilan yiqiladi — bu extractor kod xatosi, tarmoq/geo bilan bog'liq
#   emas (bir nechta havola bilan tasdiqlandi).
# - XNXX, TXXX: bosh sahifadagi video ro'yxati to'liq JS orqali render qilinadi, xom
#   HTML'da video havolalari umuman yo'q — curl_cffi bilan statik o'qib bo'lmaydi.
# - SpankBang: bosh sahifa so'rovi 403 qaytaradi.
# - Eporner, RedTube, YouPorn: VPS IP'si Fransiyaga geolokatsiya qilingani sababli
#   (xuddi CLAUDE.md'dagi "Fransiya IP muammosi"dagi kabi) yosh tasdiqlash devori
#   ko'rsatiladi, ro'yxat sahifasi umuman ochilmaydi.
# - ThisVid: 2026-08-10 rotatsiyadan CHIQARILDI — foydalanuvchi /random orqali gay
#   kontent kelayotganini bildirdi, ThisVid.com asosan gay/bi mavzuli tube-sayt bo'lgani
#   uchun (boshqa uchtasidan farqli) bosh sahifadagi ko'p video slug/sarlavhada "gay"
#   so'zi aniq ko'rinmasligi mumkin, shuning uchun keyword-filtr yagona himoya bo'la
#   olmaydi — eng ishonchli yechim shu manbani butunlay o'chirish.

# 2026-08-16 (foydalanuvchi so'rovi): TNAFlix rotatsiyadan chiqarildi — yuklab olish
# tezligi sinovda o'ta past chiqdi (~140KB/s'gacha tushib qoladi, XHamster/Noodle esa
# ~6-7MB/s). Ro'yxat TARTIBLI — teng ehtimollik bilan tasodifiy EMAS, `pick_random_url()`
# avval birinchisini sinaydi, faqat u bo'sh qaytsa keyingisiga o'tadi.
#
# 2026-08-24 (foydalanuvchi so'rovi): XHamster BUTUNLAY OLIB TASHLANDI — jonli
# diagnostika bilan tasdiqlangan, TUZATIB BO'LMAYDIGAN nuqson topildi: XHamster
# videolarining aksariyati (agar barchasi bo'lmasa) taxminan ~2:05 belgisidan keyin
# manba (server) tomonida ATAYLAB butunlay xiralashtirilgan (blur) holatga o'tkaziladi
# — bu bitreyt/tarmoq/bot kodi bilan bog'liq emas, cookie bilan chetlab o'tilmaydi
# (`parental-control` cookie'sini olib tashlab sinaldi — natija bayt-baytiga bir xil
# chiqdi), lokal qayta siqish (480p re-encode) bilan ham tiklanmaydi (ma'lumot allaqachon
# yo'q). ffmpeg qayta kodlashda "mmco: unref short failure"/"reference picture missing"
# xatolari chiqdi — bu taxminan 2:05'da butunlay boshqa (ataylab past sifatli) oqim
# ulanishini ko'rsatadi, ehtimol pullik a'zolikka undash uchun. To'liq tekshiruv
# tafsilotlari CLAUDE.md'da ("XHamster — tuzatib bo'lmaydigan blur muammosi" bo'limi).
_PROVIDERS = [_noodle_urls]


def pick_random_url() -> str | None:
    """NoodleMagazine'dan (2026-08-24'dan beri yagona provayder — XHamster nuqson tufayli
    olib tashlandi) ilgari (`mark_random_seen` bilan) belgilanmagan tasodifiy video havolasini
    qaytaradi. Diqqat: tarmoq so'rovlari sinxron (bloklovchi) — chaqiruvchi tomon buni
    executor'da ishga tushirishi kerak. Provayder bo'sh/butunlay ko'rilgan bo'lsa, ro'yxat
    tozalanib qaytadan boshidan aylanadi (video'lar tugab qolmasligi uchun)."""
    for provider in _PROVIDERS:
        urls = provider()
        if not urls:
            continue
        unseen = [u for u in urls if not cache_db.is_random_seen(u)]
        if unseen:
            return random.choice(unseen)

    # Ikkala provayder ham bo'sh yoki hammasi ko'rilgan — keshni tozalab qaytadan urinamiz.
    cache_db.clear_random_seen()
    for provider in _PROVIDERS:
        urls = provider()
        if urls:
            return random.choice(list(urls))
    return None


# --- Tegga (hashtag) asoslangan qidiruv (2026-08-10) ------------------------------------
# Foydalanuvchi botga to'g'ridan-to'g'ri "#tag" (masalan "#milf") deb yozsa, umumiy
# /random'dan farqli — natija DOIM shu bitta tegga mos (bir turdagi) videolardan bo'ladi.
# Faqat haqiqiy tag-brauzer sahifasiga ega saytlar ishlatiladi:
# - NoodleMagazine: `/video/{tag}?len=short` — yuqoridagi `_noodle_short_ids`da trending
#   teglar uchun ishlatiladigan xuddi shu sahifa, faqat bu yerda tag foydalanuvchidan keladi.
# - XHamster: `/tags/{tag}` — alohida tag-brauzer sahifasi.
# - TNAFlix: SINALDI, lekin QO'SHILMADI — `/search/{tag}/` doim 404 qaytaradi va tegdan
#   qat'i nazar bir xil 12 ta umumiy natijani ko'rsatadi (soxta/generic fallback sahifa,
#   haqiqiy qidiruv emas) — 2026-08-10 bir nechta har xil tag ("milf", "asian", mavjud
#   bo'lmagan tag) bilan tasdiqlandi, barchasida natija bir xil chiqdi.


def _noodle_tag_urls(tag: str) -> set[str]:
    try:
        resp = curl_requests.get(f"{_NOODLE_BASE}/video/{tag}?len=short", impersonate="chrome", timeout=_TIMEOUT)
        ids = set(_NOODLE_WATCH_ID_RE.findall(resp.text))
        return {_noodle_url_for(vid) for vid in ids}
    except Exception:
        logger.warning("noodlemagazine tag sahifasini olib bo'lmadi: %s", tag)
        return set()


def _xhamster_tag_urls(tag: str) -> set[str]:
    try:
        resp = curl_requests.get(f"https://xhamster.com/tags/{tag}", impersonate="chrome", timeout=_TIMEOUT)
        return set(_XHAMSTER_RE.findall(resp.text))
    except Exception:
        logger.warning("xhamster tag sahifasini olib bo'lmadi: %s", tag)
        return set()


# 2026-08-24: `_xhamster_tag_urls` ro'yxatdan olib tashlandi — sababi yuqoridagi
# `_PROVIDERS`dagi izohda (XHamster'ning tuzatib bo'lmaydigan blur nuqsoni). Funksiyaning
# o'zi kodda QOLDIRILDI (o'lik kod, zararsiz) — kelajakda XHamster muammosi hal bo'lsa
# yoki manba sifatida boshqa maqsadda kerak bo'lib qolsa, qayta ulash oson bo'lishi uchun.
_TAG_PROVIDERS = [_noodle_tag_urls]


def pick_url_for_tag(tag: str) -> str | None:
    """Berilgan tegga mos, ilgari ko'rsatilmagan va man etilgan kategoriyaga
    (`_EXCLUDED_TAG_RE`) mos kelmaydigan tasodifiy video havolasini qaytaradi.
    Hozircha yagona provayder (NoodleMagazine, 2026-08-24'dan — XHamster olib tashlandi)
    natijalaridan tasodifiy tanlanadi. Tegning o'zi man etilgan kalit so'zga (masalan
    "gay") mos kelsa — umuman qidirilmasdan None qaytariladi (foydalanuvchi hashtag
    orqali oldingi cheklovni chetlab o'tolmasin)."""
    if _EXCLUDED_TAG_RE.search(tag):
        return None

    urls: set[str] = set()
    for provider in _TAG_PROVIDERS:
        urls |= provider(tag)
    urls = {u for u in urls if not _EXCLUDED_TAG_RE.search(u)}
    if not urls:
        return None

    unseen = [u for u in urls if not cache_db.is_random_seen(u)]
    if not unseen:
        unseen = list(urls)

    return random.choice(unseen)
