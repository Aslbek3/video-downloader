import os

from dotenv import load_dotenv

load_dotenv(override=True)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Vergul bilan ajratilgan Telegram user ID'lar. Bo'sh qoldirilsa — bot hammaga ochiq.
ALLOWED_USER_IDS = [
    int(x) for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip().isdigit()
]

# Mahalliy Bot API server (telegram-bot-api, boshqa botlar bilan umumiy konteyner) —
# standart Bot API'ning 50MB yuklash chegarasini 2GB'gacha chetlab o'tish uchun.
LOCAL_API_URL = os.getenv("LOCAL_API_URL", "")

DOWNLOAD_DIR = os.getenv("DOWNLOAD_DIR", "/tmp/video_downloader")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# Yuklab olingan videolar arxivlanadigan private kanal — bir xil havola qayta so'ralsa,
# qaytadan yuklamasdan shu kanaldan foydalanuvchiga copy_message bilan yuboriladi.
STORAGE_CHANNEL_ID = os.getenv("STORAGE_CHANNEL_ID", "")

CACHE_DB_PATH = os.path.join(BASE_DIR, "cache.sqlite3")

PORNHUB_USERNAME = os.getenv("PORNHUB_USERNAME", "")
PORNHUB_PASSWORD = os.getenv("PORNHUB_PASSWORD", "")

# Brauzerdan eksport qilingan cookies.txt (Netscape format) — captcha talab qiladigan
# saytlarda username/password o'rniga shu ishlatiladi (qo'lda bir marta login qilingan
# brauzer sessiyasi asosida, avtomatik login/captcha umuman kerak bo'lmaydi).
COOKIES_FILE = os.path.join(BASE_DIR, "cookies.txt")

MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "2000"))
# 2026-12-10 (foydalanuvchi so'rovi): 2 edi — VPS yuklamasini kamaytirish uchun
# standart 1ga tushirildi (anibla_bot kabi, bir vaqtda faqat bitta video).
MAX_CONCURRENT_DOWNLOADS = int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "1"))

# Adminga hajm tasdig'i so'rovlari va limitdan o'tish xabarlari shu ID'ga yuboriladi.
# `.isdigit()` emas, `int()`/try-except ishlatiladi — kanal ID'lari manfiy bo'ladi
# (masalan "-1001234567890"), `.isdigit()` esa "-" belgisini raqam deb hisoblamas edi.
_admin_id_raw = os.getenv("ADMIN_ID", "").strip()
try:
    ADMIN_ID = int(_admin_id_raw)
except ValueError:
    ADMIN_ID = None

# Yuklab olish jarayonida (fayl to'liq tugashini kutmasdan) hajm shu chegaradan oshsa
# admin tasdig'i so'raladi; SIZE_HARD_LIMIT_MB'dan oshsa admin so'ralmasdan avtomatik
# bekor qilinadi (Telegram'ning amaldagi yuklash chegarasiga yaqinlashgani uchun).
SIZE_WARN_MB = int(os.getenv("SIZE_WARN_MB", "1024"))
SIZE_HARD_LIMIT_MB = int(os.getenv("SIZE_HARD_LIMIT_MB", "1843"))
ADMIN_APPROVAL_TIMEOUT_SEC = int(os.getenv("ADMIN_APPROVAL_TIMEOUT_SEC", "300"))

# Video davomiyligi shundan uzun bo'lsa, hajmidan qat'iy nazar so'rov boshida rad etiladi.
MAX_DURATION_SEC = int(os.getenv("MAX_DURATION_SEC", "1800"))

# Shu domenlardan kelgan havolalarda sifat tanlash tugmalari o'tkazib yuborilib,
# avtomatik AUTO_FETCH_QUALITY bilan darhol navbatga qo'shiladi.
AUTO_FETCH_HOSTS = [
    h.strip().lower() for h in os.getenv("AUTO_FETCH_HOSTS", "noodlemagazine").split(",") if h.strip()
]
AUTO_FETCH_QUALITY = os.getenv("AUTO_FETCH_QUALITY", "360p")

# Kuniga shu soatlarda (RANDOM_POST_TIMEZONE bo'yicha) saytdan tasodifiy video tanlanib
# RANDOM_POST_CHAT_ID'ga avtomatik yuboriladi (/random buyrug'i esa istalgan vaqt qo'lda ishlaydi).
RANDOM_POST_HOURS = [
    int(h.strip()) for h in os.getenv("RANDOM_POST_HOURS", "10,16,22").split(",") if h.strip().isdigit()
]
# Aniq soat boshida (:00) emas — boshqa serverdagi cron/servislar bilan bir vaqtda
# yuklanib qolmasligi uchun daqiqa siljitilgan (masalan resurs monitoring ham shunday).
RANDOM_POST_MINUTE = int(os.getenv("RANDOM_POST_MINUTE", "47"))
RANDOM_POST_TIMEZONE = os.getenv("RANDOM_POST_TIMEZONE", "Asia/Tashkent")

# Kunlik avto-post qayerga yuborilishi (kanal yoki shaxsiy chat) — ADMIN_ID'dan ATAYLAB
# ALOHIDA o'zgaruvchi (2026-08-16): ADMIN_ID hajm-limit bildirishnomalari va admin-only
# tekshiruvlar uchun ishlatilishda davom etadi, shuni kanalga almashtirib qo'ysak o'sha
# funksiyalar buziladi. Bo'sh qoldirilsa ADMIN_ID'ga tushib qoladi (eski xatti-harakat).
# `.isdigit()` emas `int()`/try-except — kanal ID'lari manfiy bo'ladi.
_random_post_chat_raw = os.getenv("RANDOM_POST_CHAT_ID", "").strip()
try:
    RANDOM_POST_CHAT_ID = int(_random_post_chat_raw) if _random_post_chat_raw else ADMIN_ID
except ValueError:
    RANDOM_POST_CHAT_ID = ADMIN_ID

# "To'ldirish" (fill) funksiyasi uchun maqsad kanallar — vergul bilan ajratilgan
# ro'yxat, postlar round-robin taqsimlanadi. Bittasi xato bersa (topilmadi/bot admin
# emas) o'sha kanal avtomatik o'chiriladi, qolganlariga davom etiladi.
FILL_CHANNEL_IDS = [
    int(x.strip()) for x in os.getenv("FILL_CHANNEL_IDS", "").split(",")
    if x.strip().lstrip("-").isdigit()
]

LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
DOWNLOADS_LOG_FILE = os.path.join(LOG_DIR, "downloads.log")
