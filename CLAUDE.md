# video-downloader — universal yt-dlp asosidagi video-yuklovchi bot

> Holat: 2026-07-27 — `anime_multi_bot` (media-animemulti, 0 ta sayt ulangan, real foydalanuvchisiz)
> loyihasi to'liq shu botga almashtirildi. Bot toke­ni ham o'sha eski botdan qayta ishlatildi —
> Telegram'dagi bot identifikatori (username) o'zgarmadi, faqat vazifasi o'zgardi.

## Maqsad

yt-dlp orqali YouTube, Instagram, TikTok, Twitter/X, Facebook, Pinterest, Twitch clip va
yt-dlp qo'llab-quvvatlaydigan boshqa saytlardan video/audio yuklab olish. Shaxsiy foydalanish.

## Fayl tuzilmasi

```
video-downloader/
├── bot.py             ← aiogram 3 handlerlar, navbat (worker pool), admin ruxsat, kesh, cookies.txt qabul qilish
├── downloader.py       ← yt-dlp wrapper: extract_info, is_live, download (sifat selektorlari), thumbnail
├── cache_db.py          ← sqlite3 kesh (url+quality -> storage kanaldagi msg_id)
├── keyboards.py           ← sifat tanlash inline tugmalari (360p/720p/480p)
├── logger_setup.py         ← umumiy logging + logs/downloads.log (har urinish: vaqt, link, natija)
├── config.py                 ← .env o'qish
├── panel.py                   ← admin tugmali boshqaruv paneli (kanal/adminlar/statistika/loglar/sifat-tekshiruv)
├── quality.py                  ← mustaqil video-sifat tekshiruvi (ffprobe/ffmpeg: blur/freeze/audio/davomiylik)
├── fill.py                      ← "to'ldirish": kanal(lar)ni tasodifiy videolar bilan avtomatik to'ldirish (2026-12-08)
├── requirements.txt
├── .env / .env.example
├── cookies.txt (runtime, gitignore'da) ← brauzerdan eksport qilingan login sessiyasi
├── cache.sqlite3 (runtime, gitignore'da)
├── logs/downloads.log          ← runtime'da yaratiladi (gitignore'da *.log)
└── venv/                          ← o'rnatilgan
```

## Arxitektura qarorlari (nima uchun shunday)

1. **Ikkita alohida Bot instance (kichik/katta fayl uchun) yozilmadi** — barcha VPS botlari
   (rasm-kes, rasm4k) local Bot API serverni **doim** ishlatadi, kichik fayllar uchun ham.
   Shu konvensiyaga ergashildi: `LOCAL_API_URL` bo'lsa, bitta `Bot` instance shu server orqali
   ishlaydi (2GB'gacha yuklash imkoni), aks holda standart Bot API'ga tushadi (50MB chegara).
   Faylni 2GB'dan katta bo'lsa — `MAX_FILE_SIZE_MB` orqali rad etiladi (7.6-band).
2. **Har video uchun majburiy ffmpeg qayta kodlash (transcode) qilinmadi** — bu juda CPU-og'ir
   bo'lardi. Buning o'rniga format selektori h264/aac (`vcodec^=avc1`, `ext=m4a`) ustuvorlikda
   tanlanadi — YouTube va aksariyat saytlarda bu formatlar allaqachon Telegram bilan mos, shuning
   uchun yt-dlp faqat remux (qayta kodlashsiz konteyner almashtirish) qiladi. Agar kelajakda
   noto'g'ri kodek bilan yuborilgan holatlar chiqsa, shunda maqsadli fallback qo'shiladi.
3. **URL registri fayl (JSON) sifatida saqlanmadi** (`anime_multi_bot`dagi `slugs.json` kabi) —
   u yerda slug doimiy referens edi (epizodlarga qayta-qayta murojaat), bu yerda esa havola
   bitta so'rov ichida bir martalik ishlatiladi (qidir → sifat tanla → yukla), shuning uchun
   xotirada (`_url_registry` dict) saqlash yetarli, restart bo'lsa eskirgan callback shunchaki
   "so'rov eskirgan" deb qaytaradi.
4. **YouTube — MUHIM CHEKLOV:** bu VPS'ning IP manzili YouTube tomonidan bot-tekshiruvga
   tortilgan ("Sign in to confirm you're not a bot"), cookies bo'lmasa YouTube'dan **hech narsa
   yuklab bo'lmaydi** (2026-07-27 test qilindi, `player_client=android` workaround ham
   yordam bermadi). Bu yt-dlp yoki kod xatosi emas — YouTube'ning datacenter IP'larga qarshi
   umumiy siyosati (`consumet`/`animekai`/`hianime` blokланishiga o'xshash, lekin sabab boshqa).
   **Yechim variantlari (hali qo'llanilmagan):** (a) brauzerdan eksport qilingan `cookies.txt`ni
   `downloader.py`dagi `yt_dlp.YoutubeDL` opsiyalariga `cookiefile` sifatida qo'shish, yoki
   (b) tashqi proksi orqali chiqish. Boshqa saytlar (TikTok, Instagram, Twitter/X, Facebook,
   Pinterest, Twitch clip) odatda bunday IP-darajasidagi bot-tekshiruvga tortilmaydi — ular
   test qilinmagan, lekin arxitektura jihatidan bir xil yo'l bilan ishlaydi.

## Pornhub login + cookies.txt (2026-07-27)

`.env`da `PORNHUB_USERNAME`/`PORNHUB_PASSWORD` bor — yt-dlp'ning `pornhub.py` extractori
buni `_get_login_info()` orqali avtomatik o'qib, login qilishga urinadi (`downloader._base_opts()`).

**Test tarixi (muammolar ketma-ket topilib tuzatildi):**
1. Faqat username/password bilan: `Unable to login: Access is restricted in your location.`
   — sabab: VPS IP'si (Contabo, `161.97.105.98`) geolokatsiya bazalarida **Fransiyaga**
   (Lauterbourg, nemis chegarasidagi shahar) tegishli chiqadi, Pornhub esa yosh tasdiqlash
   qonuni sababli 2025'dan beri Fransiyani butunlay bloklagan — login/parolga bog'liq emas.
2. Keyingi urinishda: `Unable to login: Invalid credentials.` — captcha ("men robot emasman")
   login sahifasida chiqqani aniqlandi, avtomatik dastur buni yecha olmaydi.
3. **Yechim — cookies.txt:** foydalanuvchi brauzerda qo'lda login qilib (captcha'ni o'zi
   yechib), "Get cookies.txt LOCALLY" kengaytmasi bilan Netscape formatdagi cookie faylini
   eksport qildi va botga hujjat sifatida yubordi.
4. **Fayl qabul qilish nosozligi:** botda `F.document` handler yo'q edi — birinchi fayl
   yo'qolib ketdi (aiogram logida "Update ... is not handled"). `bot.py`ga
   `handle_document()` qo'shildi (`message.bot.download(message.document, destination=config.COOKIES_FILE)`).
5. **Local Bot API path muammosi:** `FileNotFoundError: /var/lib/telegram-bot-api/...` —
   local Bot API server konteyner ichida shu yo'lga yozadi, lekin bot.py host'da ishlaydi
   va bu yo'l unga ko'rinmaydi. `rasm-kes`dagi bilan bir xil andoza qo'llanildi:
   `build_bot()`da `SimpleFilesPathWrapper(server_path="/var/lib/telegram-bot-api",
   local_path="/var/lib/docker/volumes/telegram-api-data/_data")` — bu ikki yo'lni
   avtomatik moslashtiradi.
6. `config.COOKIES_FILE` (`cookies.txt`, gitignore'da) mavjud bo'lsa, `downloader._base_opts()`
   uni `cookiefile` sifatida **username/password bilan BIRGA** beradi (`elif` emas, ikkalasi
   ham) — cookie orqali extractor `is_logged()` allaqachon login ekanini aniqlasa captcha
   umuman kerak bo'lmaydi; agar cookie yetarli bo'lmasa, extractor username/password bilan
   qayta login (POST) qilishga urinadi, endi cookie kontekstida bloklanmasligi mumkin.
7. Boshqa saytlar (xhamster, xvideos) uchun ham xuddi shu `cookiefile` global qo'llanadi —
   extractor login talab qilmasa shunchaki e'tiborsiz qoldiradi.

## Fransiya IP muammosi — ko'p saytlarga taalluqli (2026-07-27)

VPS IP'si (`161.97.105.98`, Contabo) geolokatsiya bazalarida **Fransiyaga** (Lauterbourg,
nemis chegarasidagi shahar) tegishli chiqadi. 2025'dan beri Fransiyada yosh tasdiqlash
("age verification") qonuni bor — ko'p katta adult saytlar shunga rioya qiladi, lekin har
xil tarzda:
- **Pornhub** — Fransiyani butunlay bloklaydi (login ham ishlamaydi, "Access is restricted
  in your location").
- **xhamster.com** — haqiqiy video o'rniga yosh tasdiqlash devorini (`"userCountry":"France"`,
  `"Verify your age as required by French law"`) ko'rsatadi, shuning uchun yt-dlp sahifadan
  video format topa olmaydi (`No video formats found!`). Test qilingan: 2 ta xhamster havolasi.
- **xvideos.com** — kamida bitta test havolada muammo boshqacha chiqdi: sahifa to'liq
  yuklandi, lekin bu video **premium/membership** kontenti ekan (`"is_membership":true`,
  faqat trailer ko'rsatiladi, to'liq video `xvideos.red`da) — bu Fransiya muammosi emas,
  alohida cheklov. Boshqa (premium bo'lmagan) xvideos havolalari test qilinmagan.

**Sinab ko'rildi va natija — YECHILMADI (2026-07-27 kechqurun):** foydalanuvchi xhamster.com'da
brauzerida yosh tasdiqlashdan shaxsan (qo'lda, real inson sifatida) o'tib, cookies.txt'ni
qayta eksport qilib yubordi (`downloader._base_opts()`dagi global `cookiefile` avtomatik
qo'llanadi, kod o'zgarishi kerak bo'lmadi). **Natija o'zgarmadi** — hali ham
`No video formats found!`. Sabab topildi: sahifa ma'lumotida `"ip_usage_type":"DCH"`
(Data Center Hosting) belgisi bor — sayt so'rovni datacenter IP'dan deb alohida aniqlagan
va tekshiruvni faqat sessiya cookie'siga emas, balki so'rovning IP-turiga qarab ham
qat'iylashtiradi. Ya'ni **real inson tasdiqlagan cookie ham yetarli emas** — bu VPS'ning
datacenter-IP tabiatidan kelib chiqadigan tub cheklov, cookie/login orqali yechilmaydi.

**Qaror:** xhamster/xvideos/pornhub uchun bundan buyon avtomatik yechim izlanmaydi.
Sabab ikkita: (1) texnik — datacenter IP cheklovi cookie bilan chetlanmaydi (proksi
kerak bo'lardi, so'ralmadi); (2) tamoyiliy — bu saytlarning tekshiruvi rasmiy yosh
tasdiqlash (child-safety) qonuniga bog'liq compliance mexanizmi, uni dasturiy
"aldash" (masalan avtomatik "18 yoshdanman" deb tasdiqlash so'rovi yuborish) atayin
qurilmaydi — faqat foydalanuvchi ShAXSAN haqiqiy brauzerda tasdiqlagan sessiyani qayta
ishlatish (yuqoridagi kabi) qabul qilinadi, bu ham amalda yordam bermadi.

**Hujjat qabul qilish:** `bot.py`da `@router.message(F.document)` — istalgan foydalanuvchi
(yoki admin) yuborgan fayl doim `cookies.txt` sifatida qayta yoziladi (`config.COOKIES_FILE`ga).
Yangi cookie kerak bo'lsa — brauzerdan qayta eksport qilib, botga fayl sifatida yuborish kifoya.

## Qo'llab-quvvatlanadigan ochiq (login talab qilmaydigan) saytlar (2026-08-01)

Foydalanuvchi "bitta saytga (NoodleMagazine) qotib qolmaslik" uchun boshqa shunga o'xshash
ochiq-havolali saytlarni so'radi. Bot **yt-dlp orqali universal** ishlagani uchun quyidagilar
uchun hech qanday qo'shimcha kod kerak emas — extractorlar allaqachon mavjud:

**XVideos, XNXX, XHamster, RedTube, YouPorn, SpankBang, Eporner, TNAFlix, DrTuber, Txxx,
ThisVid, NoodleMagazine.**

**Diqqat — test metodikasi:** yt-dlp'ning o'z test to'plamidagi yillar oldingi namuna
havolalari bilan sinalganda ko'pchiligi "video topilmadi/o'chirilgan" xato berdi — bu aynan
o'sha eski videolarning o'chirilgani bilan bog'liq, saytning o'zi ishlamasligi bilan EMAS
(NoodleMagazine ham xuddi shunday eski-havola xatosini berdi, lekin foydalanuvchi buni
haqiqiy joriy havola bilan muvaffaqiyatli ishlatgan). Shu eski havolalar bilan haqiqatan
LIVE tekshirilgani: **TNAFlix, Txxx, ThisVid** (formatlar topildi, sarlavha o'qildi).

**xhamster / xvideos (premium) / pornhub** — bular Fransiya datacenter-IP cheklovi tufayli
allaqachon muammoli deb hujjatlashtirilgan (yuqoridagi "Fransiya IP muammosi" bo'limiga
qarang) — qayta tekshirishga hojat yo'q, sabab bir xil.

**Xulosa:** yangi sayt qo'shish so'ralganda avval `yt-dlp --list-extractors` dan
tekshiring — aksariyat mashhur "ochiq" (login'siz) saytlar allaqachon bor, faqat haqiqiy
joriy havola bilan sinab ko'rish kifoya.

## /random ko'p-sayt manbasi (2026-08-03)

Ilgari `/random` faqat NoodleMagazine'dan video tanlar edi (`random_source.py`da
`_BASE` hardcoded edi). Endi `random_source._PROVIDERS` — bir nechta saytning bosh
sahifasidan real vaqtda video havolalarini terib oladigan funksiyalar ro'yxati, har
chaqiruvda ulardan biri teng ehtimollik bilan tanlanadi:

**Rotatsiyada (real havola bilan yt-dlp orqali tasdiqlangan):** NoodleMagazine, XHamster,
TNAFlix, ThisVid.

**Sinovdan o'tkazilgan, lekin QO'SHILMAGAN saytlar** (`random_source.py` faylining
oxiridagi izohda ham yozilgan):
- **XVideos** — bosh sahifadagi istalgan video havolasi yt-dlp'da barqaror ravishda
  `No video formats found!` beradi (bir nechta har xil havola bilan tekshirildi). Bu
  faqat `/random`ga emas — umuman xvideos havolalariga (qo'lda yuborilganda ham)
  tegishli muammo, sabab hali aniqlanmagan.
- **DrTuber** — yt-dlp extractori har doim `TypeError: list indices must be integers
  or slices, not str` bilan yiqiladi — bu extractor kod xatosi (tarmoq/geo emas).
- **XNXX, TXXX** — bosh sahifadagi video ro'yxati to'liq JS orqali render qilinadi, xom
  HTML'da havola umuman yo'q (`curl_cffi` bilan statik olib bo'lmaydi).
- **SpankBang** — bosh sahifa so'rovi 403 qaytaradi.
- **Eporner, RedTube, YouPorn** — yuqoridagi "Fransiya IP muammosi"ga o'xshab, VPS
  IP'si Fransiyaga geolokatsiya qilingani sababli yosh tasdiqlash devori ko'rsatiladi,
  ro'yxat sahifasi umuman ochilmaydi.

**Diqqat — ThisVid davomiylik metadatasi yo'q:** yt-dlp'ning ThisVid extractori
`duration`ni qaytarmaydi (`None`), shuning uchun 30-daqiqalik oldindan tekshiruv
(`MAX_DURATION_SEC`) ThisVid videolari uchun ishlamaydi (bu qo'lda yuborilgan
havolalarga ham tegishli, `/random`ga xos emas). Amalda yakuniy himoya —
yuklab olish paytidagi hajm chegarasi (pastga qarang) baribir ishlaydi.

**Hajm cheklovi — ADMIN'dan so'ramasdan avtomatik pasayish:** oddiy (qo'lda so'ralgan)
yuklab olishda hajm `SIZE_WARN_MB` (1GB)dan oshsa ADMIN'ga tasdiq so'rovi yuboriladi
(`_request_admin_size_approval`) — bu interaktivlik `/random` uchun (kunlik avto-post
ham shu yo'l bilan ishlaydi) mos emas. Shuning uchun navbatga qo'shilganda
`is_random: True` bayrog'i qo'yiladi, `_download_worker` buni ko'rib
`_download_random_with_fallback()`ni chaqiradi:
- `AUTO_FETCH_QUALITY` faqat `360p`/`480p` bo'lishi mumkin (720p hech qachon —
  `_send_random_video`da himoya bor, config boshqacha qiymatga o'zgarib qolsa ham
  360p'ga tushiriladi).
- Hajm `SIZE_WARN_MB` (1GB)dan oshsa: agar sifat `480p` bo'lsa avtomatik `360p`ga
  tushadi (ADMIN so'ralmaydi); `360p`da ham oshsa — shu nomzod tashlab yuborilib,
  butunlay boshqa tasodifiy video tanlanadi (`_pick_random_candidate()` orqali,
  jami 3 marta nomzod almashtirishga urinadi).
- Hajm `SIZE_HARD_LIMIT_MB` (1.8GB)dan oshsa — bu holat "yakuniy" hisoblanadi
  (`terminal["hit"]`), sifat/nomzod almashtirishga urinilmaydi, foydalanuvchiga
  xuddi oddiy oqimdagidek xato xabari ko'rsatiladi.
- Muvaffaqiyatli yuklangan haqiqiy `(url, quality)` (nomzod almashgan bo'lsa
  boshlang'ich navbat qiymatlaridan farq qilishi mumkin) keshga va logga aynan shu
  holida yoziladi.
- **Format/mavjudlik xatosida ham nomzod almashtiriladi (2026-08-03 tuzatildi):**
  ilgari faqat hajm-asosli `DownloadAborted` tutilar edi — agar `downloader.download()`
  boshqa sabab bilan (`DownloadError`, masalan yt-dlp "Requested format is not
  available" yoki "video o'chirilgan") yiqilsa, xatolik to'g'ridan-to'g'ri
  foydalanuvchiga chiqib, shu random-post urinishi butunlay muvaffaqiyatsiz
  tugar edi (real testda XHamster'da bir necha marta shunday chiqdi). Endi
  `except downloader.DownloadError` ham tutiladi — sifat ladder'ini tashlab,
  darhol yangi tasodifiy nomzodga o'tiladi (xuddi hajm-fallback kabi).

## Ikkinchi bot — video-downloader-2 (kanalga avto-post, 2026-08-03)

Foydalanuvchi yana bitta manzilga (kanal `-1004444480750`) ham `/random` avtopost
kerakligini so'radi, shart bilan: ikki manzil bir xil videoni ikkalasiga ham
yubormasin. Yechim **ikkinchi bot** (`@saytdanavto_bot`, PM2 `media-video-dl2`,
papka `../video-downloader-2/`) — shu loyihaning to'liq nusxasi, faqat quyidagilar
farq qiladi:

- **Alohida `.env`/token/PM2 process** — mustaqil bot sifatida ishlaydi.
- **`ADMIN_ID=-1004444480750`** — bu yerda haqiqiy admin emas, MAQSAD KANAL. Mavjud
  `_random_poster_loop` kodi o'zgartirilmasdan `config.ADMIN_ID`ga post qilaveradi —
  shu orqali kanalga yo'naltirilgan. Yon ta'sir: agar kimdir bu botga qo'lda 1GB'dan
  katta video havolasi yuborsa, hajm-tasdiq so'rovi ham shu kanalga tushadi — bu
  botning asosiy vazifasi uchun muammo emas (bot faqat avto-random-post uchun
  ishlatiladi, oddiy foydalanuvchi oqimi kutilmagan).
- **`STORAGE_CHANNEL_ID` bo'sh** — ikkinchi bot birinchi botning arxiv kanaliga a'zo
  emas (Telegram msg-id'lar botlar orasida ishlamaydi), shuning uchun kesh
  o'chirilgan holatda ishlaydi (video to'g'ridan-to'g'ri kanalga yuklanadi).
- **`random_seen` — UMUMIY, `cache` — ALOHIDA:** `cache_db.py`da endi ikkita ulanish
  bor. `random_seen` (qaysi URL allaqachon /random orqali ko'rsatilgan) qat'iy
  belgilangan umumiy faylda saqlanadi:
  `SHARED_RANDOM_SEEN_DB_PATH = "/root/vps/projects/telegram/video-downloader/shared_random_seen.sqlite3"`
  — ikkala bot ham shu bitta faylni o'qiydi/yozadi, shuning uchun bitta video
  qaysi botdan yuborilishidan qat'i nazar ikkinchisiga hech qachon takrorlanmaydi
  (dublikatsiz kanal talabi shu orqali ta'minlanadi). `cache` jadvali (Telegram
  msg-id keshi) esa bot-ga xos bo'lgani uchun har birida mahalliy `cache.sqlite3`da
  qoladi, umumiy emas.
- **Jadval bir xil** — `RANDOM_POST_HOURS=10,16,22`, `RANDOM_POST_MINUTE=47`,
  `RANDOM_POST_TIMEZONE=Asia/Tashkent` — ikkala bot ham bir xil vaqtlarda,
  ketma-ket (parallel emas — poyga sharoitidan qochish uchun) o'z manziliga video
  yuboradi.
- **`config.py` ADMIN_ID parsing xatosi tuzatildi:** eski kod `_admin_id_raw.isdigit()`
  bilan tekshirardi — bu manfiy sonlarni ("-1004444480750" kabi kanal ID'larini)
  raqam emas deb hisoblab, `ADMIN_ID`ni `None` qilib qo'yardi. Endi `int()`/try-except
  ishlatiladi (ikkala nusxada ham tuzatildi).
- **`/random` qo'lda buyrug'i:** bot1 (`media-video-dl`)da o'zgarishsiz — faqat
  yozilgan chatga javob beradi. Bot2 (`media-video-dl2`)da esa **2026-08-03
  o'zgartirildi** — foydalanuvchi kanalga tushmayotganini bildirgach, endi bu
  botda `/random` (qo'lda ham) doim `config.ADMIN_ID` (ya'ni kanal)ga yuboriladi,
  yozilgan chatga emas; agar chatning o'zi kanal bo'lmasa, so'rovchiga qisqa
  "Kanalga yuborilmoqda..." tasdig'i ko'rsatiladi (aks holda video qayerga
  ketganini bilmay qolar edi).
- **`curl_cffi` versiyasi PINLANGAN (`requirements.txt`da `==0.15.0`):** ikkinchi
  bot uchun yangi venv yaratilganda `curl_cffi` versiyasiz talab qilingani sababli
  pip eng yangisini (`0.16.0`) o'rnatdi — bu yt-dlp'ning `ImpersonateTarget()`ni
  aniqlashini buzib qo'ydi (`YoutubeDLError: Impersonate target "" is not
  available`, real testda `/random` avtopostida chiqdi). `0.15.0`ga tushirilgach
  tuzaldi. Kelajakda `pip install -r requirements.txt` qilinganda endi bu versiya
  qat'iy o'rnatiladi, muammo takrorlanmasligi kerak — lekin `curl_cffi`ni
  yangilashdan oldin (`pip install --upgrade curl_cffi`) doim shu impersonatsiya
  ishlashini qayta tekshiring.

## Sifat tanlash

Har video uchun 3 ta variant: **360p** (tavsiya etiladi, asosiy tugma), **720p**, **480p** —
`downloader.QUALITY_FORMATS` ichida format selektor sifatida belgilangan (haqiqiy mavjud
formatlarni saytdan so'rab ro'yxat qilish o'rniga — bu ancha saytlar orasida universal
ishlaydigan sodda yondashuv). 2026-07-27: 1080p olib tashlandi, 360p asosiy/katta tugma
qilindi (foydalanuvchi eng ko'p shuni ishlatadi — hajm kichik bo'lishi uchun); audio (MP3)
yuklab olish ham butunlay olib tashlandi (kerak emasligi aytildi) — endi faqat video.

## Kesh (storage kanal orqali qayta yuklamaslik)

2026-07-27 qo'shildi — bir xil havola (aynan bir `url`+`quality` kombinatsiyasi) qayta
so'ralganda video qaytadan yuklanmaydi, tarmoq/CPU yukini kamaytirish uchun.

- Private kanal (`.env`dagi `STORAGE_CHANNEL_ID`, bot admin qilib qo'shilgan) — birinchi
  yuklashda video (+ thumbnail rasm) foydalanuvchiga emas, avval shu kanalga yuboriladi,
  keyin foydalanuvchiga `bot.copy_message()` bilan (qayta yuklamasdan, Telegram serverida
  nusxalanadi) yetkaziladi.
- `cache_db.py` — `cache.sqlite3` (stdlib `sqlite3`, gitignore'da), jadval
  `cache(url, quality, video_msg_id, photo_msg_id)`. Kalit — `(url, quality)` juftligi.
- Keyingi so'rovda `bot._try_send_from_cache()` avval keshni tekshiradi — topilsa,
  kanaldagi xabar(lar)ni to'g'ridan-to'g'ri foydalanuvchiga `copy_message` qiladi va
  yuklab olish butunlay o'tkazib yuboriladi (`log_attempt(..., "keshdan yuborildi")`).
- Agar kanaldagi xabar o'chirilgan bo'lsa (`copy_message` xato qaytarsa) — eskirgan kesh
  yozuvi avtomatik o'chiriladi va oddiy yuklab olish yo'liga qaytiladi.
- `STORAGE_CHANNEL_ID` bo'sh bo'lsa — kesh butunlay o'chirilgan holatda ishlaydi (eski
  xatti-harakat: video to'g'ridan-to'g'ri foydalanuvchiga yuklanadi va yuboriladi).

## Thumbnail (video preview rasmi)

Har video yuklab bo'lingach, `downloader._generate_thumbnail()` ffmpeg orqali videoning
~10% ichkarisidan (1-5s oralig'ida, qora/fade-in kadrga tushmasin deb) bitta JPEG kadr
oladi, 320px'ga scale qiladi va `bot.py`da `send_video(..., thumbnail=...)` orqali
biriktiradi. Avval thumbnail berilmagani uchun Telegram ba'zan qora preview ko'rsatib
turgan edi (2026-07-27 tuzatildi).

## Navbat (queue)

Bitta `asyncio.Queue` + `MAX_CONCURRENT_DOWNLOADS` ta worker task (`.env`, standart
**1** — 2026-12-10'da 2'dan tushirildi, VPS CPU yuklamasini kamaytirish uchun,
pastga qarang) — bir vaqtda shuncha yuklab olish parallel ketadi, qolgani navbatda
kutadi. `fill.py` ham AYNAN shu sozlamadan o'qiydi (o'zining qattiq "2 worker"i
emas) — ikkalasi bitta joydan boshqariladi. Redis yo'q, hammasi jarayon xotirasida —
bot restart bo'lsa navbat tozalanadi (foydalanuvchi qayta havola yuborishi kerak
bo'ladi).

## Anti-bot himoya (curl_cffi impersonatsiya)

Ko'p saytlar (Cloudflare, va NoodleMagazine kabi ayrim saytlarning o'z himoyasi) so'rov
brauzerga o'xshamasa oddiy `urllib` bilan 403 qaytaradi. Yechim: `curl_cffi` o'rnatilgan
(`requirements.txt`) va `downloader._base_opts()` da barcha so'rovlar uchun global
`impersonate: ImpersonateTarget()` o'rnatilgan — bu barcha extractorlarga (generic ham,
maxsus extractorlar ham, masalan `NoodleMagazineIE`) taalluqli.

**Diqqat:** Python API'da `impersonate: ""` ISHLAMAYDI — yt-dlp ichida
`if impersonate_target := self.params.get('impersonate')` bo'sh stringni falsy deb
o'tkazib yuboradi (faqat CLI `--impersonate=""` to'g'ri ishlaydi, chunki u avval
`ImpersonateTarget.from_str()` orqali o'tadi). Har doim `ImpersonateTarget()` obyektini
ishlating (`from yt_dlp.networking.impersonate import ImpersonateTarget`).

## Video "qora ekran + 00:00" muammosi (tuzatildi, 2026-07-27)

1080p/720p'da video+audio **merge** qilinganda ffmpeg standart holda moov atom'ni fayl
oxiriga yozadi (faststart emas) — Telegram bunday videoni qora ekran + 00:00 davomiylik
bilan ko'rsatadi to'liq qayta ishlangunga qadar. Tuzatish:
1. `downloader.download()` video merge opsiyalariga `postprocessor_args: {"Merger": ["-movflags", "+faststart"]}` qo'shildi — moov boshqa boshiga ko'chadi.
2. `download()` endi `DownloadResult(path, duration, width, height)` qaytaradi (oldin faqat path edi); `bot.py`dagi `send_video`/`send_audio` chaqiruvlariga bu metadata endi aniq uzatiladi — Telegram thumbnail/duration'ni o'zi taxmin qilishga majbur bo'lmaydi.

## Xatolarni boshqarish

`downloader.DownloadError` — foydalanuvchiga ko'rsatiladigan tushunarli xabar bilan.
`downloader._classify_error()` xom yt-dlp xatosini (login/cookies, unavailable, geo-block,
429 va h.k.) taniydigan kalit so'zlarga qarab tasniflaydi. Tanilmagan xatolar uchun umumiy
"Yuklab olishda xatolik yuz berdi" ko'rsatiladi — xom traceback foydalanuvchiga chiqmaydi,
faqat `pm2 logs`ga (`logger.exception`) yoziladi.

## Logging

- Umumiy jarayon loglari: `pm2 logs media-video-dl` (stdout, boshqa botlar bilan bir xil).
- Har bir yuklab olish urinishi: `logs/downloads.log` — vaqt, user_id, sifat, natija, link
  (`logger_setup.log_attempt`, `RotatingFileHandler`, 5MB x 3 backup).

## .env

- `BOT_TOKEN` — eski `anime_multi_bot`dan qayta ishlatildi (xohlasangiz BotFather'da yangi
  bot yaratib, shu qatorni almashtirishingiz mumkin — kod tomonidan hech narsa o'zgarmaydi).
- `ALLOWED_USER_IDS` — bo'sh = bot hammaga ochiq. `/addadmin <id>` orqali cheklash mumkin.
- `LOCAL_API_URL` — `http://127.0.0.1:8081`, boshqa botlar (rasm-kes, rasm4k, anibla_bot)
  bilan umumiy `telegram-api-server` konteyneri.
- `MAX_FILE_SIZE_MB` — standart 2000 (2GB, local API server chegarasi).
- `MAX_CONCURRENT_DOWNLOADS` — standart **1** (2026-12-10'da 2'dan tushirildi — ikki
  parallel ffmpeg sifat-tekshiruvi CPU'ni 100%ga olib chiqqan edi). `fill.py` ham
  shu BITTA sozlamadan o'qiydi — oshirsangiz ikkisiga ham ta'sir qiladi.
- `FILL_CHANNEL_IDS` — "to'ldirish" (`adm:fill`) funksiyasi uchun maqsad kanal(lar), vergul
  bilan ajratilgan (masalan `-1001111111111,-1002222222222`). `bot.py`'dagi
  `_persist_channel_id` orqali panelda kanal ulansa/uzilsa (`🔌 Kanal` ekrani)
  bu ham AVTOMATIK shu BITTA kanalga tenglashtiriladi (2026-12-10'da tuzatildi —
  avval mustaqil edi, kanal almashtirilganda "to'ldirish" eski kanalga qo'yishda
  davom etib qolardi). Qo'lda alohida sozlash endi odatda shart emas.
  qilish kerak, aks holda "▶️ Boshlash" tugmasi "sozlanmagan" deb rad etadi.

## PM2

- **Nom:** `media-video-dl` (nomenklatura: `media-XXX` = kontent bot)
- **Joylashuvi:** `/srv/media/video-downloader` (2026-10-29 migratsiyadan keyin; eski
  `/root/vps/projects/telegram/video-downloader` endi faqat arxiv/rollback uchun turadi).
- **Daemon:** `media` oilasining o'z pm2'si — `PM2_HOME=/srv/media/.pm2`.
- **Ishga tushirish:** `PM2_HOME=/srv/media/.pm2 pm2 start bot.py --name media-video-dl --interpreter venv/bin/python --cwd /srv/media/video-downloader`
- **Qayta ishga tushirish:** `PM2_HOME=/srv/media/.pm2 pm2 restart media-video-dl`
- **Loglar:** `PM2_HOME=/srv/media/.pm2 pm2 logs media-video-dl --lines 50`
- **Yuklab olish tarixi:** `tail -f logs/downloads.log`

## Git / GitHub

- **Remote:** `https://github.com/Aslbek3/video-downloader`, branch `main`.
- `/srv/media/video-downloader` — to'liq ishlaydigan git papkasi (2026-12-08'da qayta
  tiklandi — migratsiya paytida `.git` ko'chmagan, lekin tarix GitHub'da saqlanib qolgan edi).
- **Push uchun token faqat `root`da** (`/root/.git-credentials`, `credential.helper=store`,
  GitHub useri `Aslbek3`) — `media` userida GitHub kalit/tokeni YO'Q. Shuning uchun
  commit/push ishlarini har doim **root sifatida**, to'g'ridan-to'g'ri
  `/srv/media/video-downloader` ichida bajarish kerak (`sudo -u media` shart emas,
  root fayllarga baribir kira oladi).
- `.gitignore` allaqachon `.env`, `cookies.txt`, `*.sqlite3`, `logs/`, `venv/`,
  `__pycache__/`ni chiqarib tashlaydi — bu fayllar HECH QACHON commit qilinmasligi kerak
  (ichida token/parol/sessiya bor).

## "To'ldirish" (fill) funksiyasi (2026-12-08)

Admin panelda `▶️ To'ldirish` tugmasi (`fill.py`) — tasodifiy manbadan (bot.py'dagi
`_pick_random_candidate` qayta ishlatiladi) video yuklab, `quality.check()` darvozasidan
o'tganini `FILL_CHANNEL_IDS` kanallariga round-robin tarzda joylaydi.

- **Sifat zanjiri:** `FILL_QUALITIES = ("720p", "480p")` — avval 720p sinaladi, yiqilsa
  (format topilmadi va h.k.) 480p'ga tushiladi (`_download_with_fallback`); ikkisi ham
  yiqilsa keyingi nomzodga o'tiladi. Yuklangan fayl `FILL_SIZE_FALLBACK_MB` (700MB)dan
  katta chiqsa — bir marta pastroq sifatga tushib qayta yuklanadi (eski katta fayl
  o'chiriladi), shundan keyin ham `MAX_FILE_SIZE_MB`dan oshsa rad etiladi.
- **Worker soni:** qattiq "2" emas — `config.MAX_CONCURRENT_DOWNLOADS` (standart 1,
  2026-12-10'da CPU 100%ga yetgani uchun 2'dan tushirildi) nechta bo'lsa, shuncha
  worker ishlaydi; asosiy navbat bilan bitta sozlama orqali boshqariladi.
- **Yuklash timeout:** `downloader.download()`ning o'zida timeout YO'Q (yt-dlp+aria2c
  sinxron chaqiruv) — `fill.py` buni `FILL_DOWNLOAD_TIMEOUT_SEC` (600s) bilan
  `asyncio.wait_for` orqali o'raydi (2026-12-10, "orqa fonda qolib ketish" shikoyati
  bilan aniqlangan — avval bitta osilib qolgan yuklash butun ishni, hisobotsiz,
  abadiy to'xtatib qo'yardi). Timeout bo'lsa ham orfan aria2c/ffmpeg subprocess
  darhol o'ldirilmaydi (faqat asyncio darajasida e'tiborsiz qolinadi) — kamdan-kam
  holda fon jarayoni o'zi tugaguncha davom etishi mumkin.
- **Rad-foiz monitoring:** oxirgi `RAD_WINDOW_SIZE` (20) urinishdan `RAD_WINDOW_THRESHOLD`
  (14)+ si sifat/hajm bo'yicha rad etilsa (tizim xatosi EMAS) — to'ldirish to'xtaydi,
  adminga "rad foizi yuqori" xabari ketadi. Bu ketma-ket-xato hisoblagichidan ALOHIDA
  (kanalga post xatosi/nomzod topilmasligi faqat ketma-ket-xatoga ta'sir qiladi).
- **Ekran:** nishon (50/100/250/500/✏️ Boshqa), ▶️ Boshlash / ⏹ To'xtatish, 🧪 Sinov
  (3 ta yuklaydi, hech qayerga qo'ymaydi, faqat logga yozadi), 🔄 Hisobni noldan.
- **Holat** `fill_state.sqlite3`da saqlanadi (nishon, qo'yilgan son, ketma-ket xato,
  kanal round-robin indeksi, o'chirilgan kanallar) — restartdan keyin hisob YO'QOLMAYDI,
  lekin avtomatik DAVOM ham ETMAYDI (admin qayta "▶️ Boshlash" bosishi kerak).
  Bitta kanal xato bersa (topilmadi/bot admin emas) avtomatik o'chiriladi, qolganlariga
  davom etiladi; hammasi o'chsa to'xtab, adminga xabar beradi.
  Ketma-ket 5 xatodan keyin ham avtomatik to'xtaydi.
- Postlarda rasm/thumbnail YO'Q — faqat video, caption = sarlavha (150 belgi) + `#<height>p`.
- `fill.router` `bot.py`'da (`fill.setup(dp)`) BARCHA boshqa routerlardan OLDIN ulanadi —
  aks holda `panel.py`dagi `F.data.startswith("adm:")` umumiy handleri `adm:fill`ni
  yutib yuboradi (panel.py o'zi o'zgartirilmagan, faqat bosh menyuga tugma qo'shilgan).
- **Muhim ishlatilgan tuzatish:** `bot.py` `pm2`da `python bot.py` deb (ya'ni `__main__`
  nomi ostida) ishga tushadi. `panel.py` va `fill.py` ichida aylanma importdan qochish
  uchun funksiya ichida `import bot as bot_module` qilinadi — bu nom `__main__`dan farqli
  bo'lgani uchun Python `bot.py`ni BUTUNLAY QAYTA bajarib, "Router is already attached"
  bilan yiqilardi (shu sabab `🎲 Random`/`🔌 Kanal`/`👥 Adminlar` tugmalari ham jim-jim
  ishlamagan). Tuzatish — `bot.py`ning boshida:
  `sys.modules.setdefault("bot", sys.modules[__name__])`.
  Agar kelajakda yana bir fayl shunga o'xshash "o'zini `import X as Y` qiladigan va
  skript sifatida ishga tushadigan" bo'lsa, xuddi shu tuzoqni eslang.

## Holat eslatmasi — "Ikkinchi bot" bo'limi haqida (2026-08-16)

Yuqoridagi "Ikkinchi bot — video-downloader-2" bo'limi **rejalashtirilgan/hujjatlashtirilgan
holatni** tasvirlaydi — amalda tekshirilganda (`pm2 list`, `ls ../video-downloader-2/`)
bunday PM2 process ham, papka ham **mavjud emas edi**. Ya'ni bot2 hech qachon serverga
qo'yilmagan yoki keyinchalik o'chirilgan. Hozircha faqat **bitta** bot (`media-video-dl`)
ishlaydi — kanalga avto-post kerak bo'lganda pastdagi "Kunlik avto-post — kanalga
yo'naltirish" bo'limidagi yechim (`RANDOM_POST_CHAT_ID`, ikkinchi bot yaratmasdan) qo'llanildi.

## Manba saytlar — faqat XHamster + NoodleMagazine (2026-08-16, tezlik sababli)

Foydalanuvchi so'rovi bilan `/random` uchun manba havzasi TORAYTIRILDI. Sabab — real
yuklab olish tezligi sinovdan o'tkazildi:
- **XHamster / NoodleMagazine:** ~6-7 MB/s (tez)
- **TNAFlix:** dastlab portlash tezligida (cache), keyin **~140-200 KB/s'gacha** tushib
  qoladi (sayt tomonidan cheklangan/throttling, bizning tarmoq emas) — 61s/5.1MB video
  **39 soniyada** yuklandi (solishtirish uchun: Telegramga yuborish shu faylning o'zi
  atigi **0.7 soniyada** ketdi — demak sekinlik HECH QACHON Telegram tomonda emas,
  har doim manba sayt tomonda).

**`random_source.py` o'zgarishi:**
- `_PROVIDERS = [_xhamster_urls, _noodle_urls]` (avval `[_noodle_urls, _xhamster_urls,
  _tnaflix_urls]` — TNAFlix chiqarib tashlandi, ThisVid allaqachon 2026-08-10'da chiqarilgan edi).
- `pick_random_url()` energi **tasodifiy `random.choice(_PROVIDERS)` EMAS** — ro'yxat
  TARTIBLI: avval birinchisi (XHamster) sinaladi, faqat bo'sh qaytsa (yoki barcha
  natijalari `random_seen`da allaqachon ko'rilgan bo'lsa) ikkinchisiga (NoodleMagazine)
  o'tiladi. Ikkalasi ham bo'sh bo'lsa — `random_seen` tozalanib qaytadan urinadi.
- `#teg` qidiruvi (`pick_url_for_tag`/`_TAG_PROVIDERS`) o'zgarmadi — u allaqachon faqat
  shu ikkita provayderdan iborat edi (TNAFlix tag-qidiruvda hech qachon bo'lmagan,
  "har doim bir xil 12 ta soxta natija" muammosi tufayli, yuqoriga qarang).

## Manba-ga qarab avtomatik sifat zanjiri (2026-08-16)

Ilgari `/random`/kunlik-post/`#teg` doim `AUTO_FETCH_QUALITY` (360p yoki 480p, 720p HECH
QACHON) bilan ishlar edi, hajm oshsa `_RANDOM_QUALITY_LADDER = {"480p": ["480p","360p"],
"360p": ["360p"]}` orqali pasayardi. Foydalanuvchi so'rovi bilan bu endi **manba saytiga
qarab** avtomatik aniqlanadi (`bot.py`, `_quality_ladder_for_url(url)`):

- **XHamster** → avval **720p**, muammo (hajm yoki "Requested format is not available" —
  sinovda ko'p XHamster video faqat 720p'da, ≤480p varianti UMUMAN yo'q ekani aniqlandi)
  bo'lsa shu candidate uchun **480p**ga tushadi.
- **NoodleMagazine** → avval **480p**, muammo bo'lsa **360p**ga tushadi.
- Boshqa (kelajakda qo'shilishi mumkin bo'lgan) domenlar uchun `AUTO_FETCH_QUALITY`
  standart bo'lib qoladi.
- Bu ladder `_download_random_with_fallback()` ichida **har bir candidate uchun qayta**
  hisoblanadi (URL asosida) — eski `_RANDOM_QUALITY_LADDER` dict butunlay olib tashlandi.
  `_send_random_video`/`handle_hashtag`dagi boshlang'ich status-xabar sifati ham shu
  funksiya orqali hisoblanadi (avvalgi "720p hech qachon tanlanmasin" himoyasi endi
  faqat NoodleMagazine uchun amal qiladi, XHamster uchun ataylab 720p'dan boshlanadi).

## `#teg` orqali yuklash — fallback ulanmagan edi (tuzatildi, 2026-08-16)

Foydalanuvchi "#mom" kabi teglarda doim "❌ Video mavjud emas yoki o'chirilgan" xatosi
chiqayotganini bildirdi. Sabab: `handle_hashtag()` navbatga qo'shganda `is_random: True`
bayrog'ini QO'YMAGAN edi — shuning uchun `_download_worker` buni oddiy (bitta urinishli,
fallbacksiz) yo'l bilan yuklardi. XHamster'da tez-tez uchraydigan "Requested format is
not available" (ko'p video faqat 720p'da, ≤360p yo'q) xatosi `_classify_error()`da
chalg'ituvchi ravishda "Video mavjud emas yoki o'chirilgan" deb ko'rsatiladi — foydalanuvchi
buni videoning haqiqatan o'chirilgani deb tushungan, aslida sabab shunchaki format-mos
kelmasligi edi.

**Tuzatish:** `handle_hashtag()` navbat elementiga endi `"is_random": True` va
`"pick_candidate": functools.partial(_pick_tag_candidate, tag)` qo'shiladi —
`_download_random_with_fallback()` shu orqali ishlaydi, faqat nomzod almashtirish
DOIM shu TEGGA cheklangan (`pick_candidate` orqali) — umumiy tasodifiy havuzga
sirg'alib ketmaydi (tag-cheklovi buzilmaydi). Real testda tasdiqlandi: 5 martalik
simulyatsiyada avval 0% (har doim xato) → tuzatishdan keyin ~80% muvaffaqiyat, sifat
zanjiri (yuqoridagi bo'limga qarang) qo'shilgach yanada yaxshilandi.

**Yakuniy xato xabari ham to'g'irlandi:** `_download_random_with_fallback()` endi
nima uchun oxir-oqibat yiqilganini kuzatib boradi (`exhausted_reason`: `"error"` /
`"no_candidates"` / `"size"`) — ilgari sabab nima bo'lishidan qat'i nazar doim
noto'g'ri "1GB'dan katta chiqdi" deyilardi, endi haqiqiy sabab (masalan oxirgi
`DownloadError` matni) ko'rsatiladi.

## Admin-tasdiq bosqichi olib tashlandi, qattiq hajm chegarasi (2026-08-16)

Foydalanuvchi so'rovi: "admin ruxsatini kerak emas, 1GB'dan video oshmasligi kerak".
`_make_size_check_cb()` (oddiy, qo'lda havola yuborilgan oqim uchun) ichidagi
`SIZE_WARN_MB`'dan oshganda ADMIN'ga tugma bilan tasdiq so'rab 5 daqiqagacha kutish
(`_request_admin_size_approval`) bosqichi BUTUNLAY olib tashlandi. Endi faqat bitta
qattiq chegara bor:
- `.env`: `SIZE_HARD_LIMIT_MB=1126` (~1.1GB, avval 1843=1.8GB edi). `SIZE_WARN_MB`
  o'zgaruvchisi endi kodda ishlatilmaydi (eski admin-tasdiq bosqichi uchun edi, .envda
  hujjat sifatida qoldirilgan).
- Shundan oshsa — **so'rovsiz avtomatik bekor qilinadi** (xuddi `/random`/tag oqimidagi
  kabi xatti-harakat, endi barcha oqimlarda bir xil).
- `_request_admin_size_approval()` funksiyasi va `admsize:` callback handler kodda
  QOLDI, lekin endi hech qayerdan chaqirilmaydi (o'lik kod, zararsiz — kelajakda kerak
  bo'lib qolsa qayta ulash mumkin).

## Kunlik avto-post — kanalga yo'naltirish (2026-08-16)

Foydalanuvchi: kunlik avto-post 3 martadan **6 martaga** (`10,15,16,17,19,22`) va
shaxsiy admin chat o'rniga **kanalga** yo'naltirilsin so'radi ("asosiy birinchi kanal" —
botning o'zi allaqachon admin bo'lgan yagona kanal, `STORAGE_CHANNEL_ID=-1003979934687`,
nomi "musrdan holis", `get_chat`/`get_chat_member` orqali tasdiqlandi).

- **`config.py`:** yangi `RANDOM_POST_CHAT_ID` (ADMIN_ID parsing bilan bir xil
  `int()`/try-except andozasi, manfiy kanal ID uchun). ADMIN_ID'dan ATAYLAB ALOHIDA —
  ADMIN_ID hajm-limit bildirishnomalari (`_make_size_check_cb`dagi "🚫 Limitdan o'tdi")
  uchun shaxsiy chat bo'lib qolishi kerak edi, aks holda kanalga tushib qolardi. Bo'sh
  qoldirilsa `ADMIN_ID`ga tushadi (eski xatti-harakat saqlanadi).
- **`.env`:** `RANDOM_POST_HOURS=10,15,16,17,19,22`, `RANDOM_POST_CHAT_ID=-1003979934687`.
- **`bot.py`:** `_random_poster_loop()` endi `config.RANDOM_POST_CHAT_ID`ga yuboradi
  (avval `config.ADMIN_ID`).
- **Muhim bug oldindan tuzatildi — ikki marta post bo'lib qolish:** `_download_worker`da
  video avval `dest_chat_id` (`STORAGE_CHANNEL_ID`)ga yuboriladi, keyin so'ragan
  `chat_id`ga `copy_message` bilan nusxalanadi. Endi `RANDOM_POST_CHAT_ID` va
  `STORAGE_CHANNEL_ID` BIR XIL kanal bo'lgani uchun (ikkalasi ham `-1003979934687`),
  `chat_id == dest_chat_id` holatida `copy_message`ni o'ziga qilish video/rasmni
  KANALDA IKKI MARTA chiqarib yuborardi. Tuzatish: `chat_id != dest_chat_id` bo'lgandagina
  `copy_message` chaqiriladi (kesh — `cache_db.save` — baribir har doim saqlanadi,
  copy'dan mustaqil). `_try_send_from_cache()` ham xuddi shunday himoyalandi (`chat_id ==
  STORAGE_CHANNEL_ID` bo'lsa kesh-yo'l butunlay o'tkazib yuboriladi, oddiy yuklash yo'liga
  tushadi) — bu ikkalasi ham amalda kam uchraydigan holat, lekin muhim edi.

## XHamster — tuzatib bo'lmaydigan blur nuqsoni, rotatsiyadan olib tashlandi (2026-08-24)

Foydalanuvchi shikoyati: "kanalga yuklagan videoni ko'rsam, hamma video yarmidan keyin
ko'rinmay qolyabdi" va aniqlashtirishda: "qo'lda qilsam muammo yo'q, lekin avto vaqt
bilan video olsa shu muammo bor". To'liq jonli diagnostika o'tkazildi (Claude tomonidan,
shu CLAUDE.md yozilgan sessiyada) — quyida xulosa, kelajakda o'zi tuzatishga urinadigan
odam uchun.

**Boshlang'ich noto'g'ri gipotezalar (rad etildi, lekin foydali yon-topilmalar berdi):**
1. Fayl uzilib/kesilib yuborilishi (upload truncation) — **rad etildi**. Haqiqiy
   avto-post pipeline'i orqali (`_pick_random_candidate` → `_download_random_with_fallback`
   → `bot.send_video`) kanalning o'ziga jonli test post yuborildi (2026-08-24, xabar
   XHamster manbasidan): diskdagi fayl hajmi va Telegram qabul qilgan `file_size` **bayt
   ma'ma bir xil** chiqdi (52316388 = 52316388), `duration`/`width`/`height` ham aynan mos
   — demak yuklab olish/yuborish zanjirida hech narsa yo'qolmaydi.
2. **Yon-topilma (hali ochiq, alohida muammo, blur bilan bog'liq emas):** XHamster'ning
   "720p" formati (`hls-XXX`, `m3u8_native`) yt-dlp tomonida `acodec: mp4a.40.2` deb
   noto'g'ri belgilanadi, lekin **haqiqiy audio strim yo'q** — xom `.ts` segmentni
   (`ffprobe -show_streams`) tekshirganda faqat `h264` (video) + `timed_id3` (metadata)
   bor, audio umuman yo'q. yt-dlp'ni eng so'nggi versiyaga yangilab ham (2026.7.4 →
   2026.8.19) sinaldi — natija bayt-baytiga bir xil (audio hamon yo'q). Progressiv
   `h264-720p` (https, ext=mp4) format ba'zan formatlar ro'yxatida ko'rinadi, lekin
   **beqaror** — bir chaqiruvda mavjud, boshqasida "Requested format is not available"
   xatosi bilan yo'qoladi (ehtimol CDN/token asosidagi tasodifiylik). Bu audio-muammosi
   XHamster'ni butunlay olib tashlash bilan avtomatik hal bo'ldi (pastga qarang), lekin
   agar kimdir kelajakda XHamster'ni qayta qo'shsa, bu alohida hal qilinishi kerak bo'lgan
   nuqson ekanini bilib qo'ying.

**Haqiqiy sabab — video 2:05 atrofida MANBA TOMONIDA ataylab xiralashtiriladi (blur):**

Bitta real videoni (`xhRR7bC`, 846s) to'liq yuklab, `ffmpeg`da bo'lak-bo'lak (0-125s va
125-250s, ya'ni aynan foydalanuvchi aytgan "2:05" chegarasida) bitreytini o'lchash orqali
tasdiqlandi:
- 0:00–2:05: **1077 kbps**
- 2:05–4:10: **337 kbps** (~3.2x past)

Kadrlarni bevosita chiqarib solishtirilganda (`ffmpeg -ss 60 -frames:v 1` va
`-ss 180 -frames:v 1`): 60-sekunddagi kadr to'liq aniq/tiniq, 180-sekunddagi kadr esa
**butunlay xiralashgan — hech qanday tafsilot yo'q, faqat rang-gradient** (JPEG hajmi
65KB'dan 8.6KB'ga tushib qoladi, bu shunchaki "past sifat" emas, balki haqiqiy
ma'lumot yo'qolishi).

**Ikkita tuzatish urinishi ham natija bermadi (rad etilgan gipotezalar):**
1. **`cookies.txt`dagi `parental-control: yes` cookie'sini olib tashlash** (XHamster'ning
   "xavfsiz rejim"i shubha qilingan edi) — qayta yuklangan fayldagi 180s kadri **avvalgisi
   bilan bayt-baytiga bir xil chiqdi** (8674 bayt, aynan bir xil JPEG). Demak cookie sabab
   emas.
2. **720p faylni lokal ravishda 480p'ga CRF-asosli qayta kodlash** (`ffmpeg -vf scale=854:480
   -crf 23`) — bitreytni tekislashga (606→181 kbps, nisbat saqlanib qoldi) yordam bermadi,
   180s kadri hamon to'liq xira chiqdi, chunki **yo'qolgan ma'lumotni qayta tiklab
   bo'lmaydi** — manbada u umuman yuborilmagan.

**Qo'shimcha texnik dalil:** qayta kodlashda ffmpeg quyidagi ogohlantirishlarni berdi:
`mmco: unref short failure`, `co located POCs unavailable`,
`number of reference frames (0+4) exceeds max (3; probably corrupt input)`,
`reference picture missing during reorder` — bular H.264 oqimida ~2:05 atrofida
**butunlay boshqa (nomos GOP/reference-frame tuzilishiga ega) oqim ulanganini** ko'rsatadi.
Ya'ni bu tasodifiy bitreyt pasayishi emas — XHamster **ataylab** ochiq (aniq) preview'dan
keyin butunlay boshqa, past sifatli/xiralashtirilgan oqimga almashtiradi (ehtimol pullik
a'zolikka undash uchun). Bu server tomonida sodir bo'ladi, bot kodi/cookie/format
tanlovi orqali chetlab o'tib bo'lmaydi.

**Qaror (foydalanuvchi so'rovi, 2026-08-24):** `random_source.py`da XHamster
`_PROVIDERS` va `_TAG_PROVIDERS`dan **butunlay olib tashlandi** — endi `/random`,
kunlik avto-post va `#tag` qidiruvi **faqat NoodleMagazine**dan ishlaydi.
`_xhamster_urls`/`_xhamster_tag_urls` funksiyalarining o'zi kodda QOLDIRILDI (o'lik
kod, zararsiz) — agar kelajakda XHamster muammosi boshqacha yo'l bilan (masalan boshqa
CDN endpoint/login orqali to'liq sifatli oqimga kirish) hal qilinsa, qayta ulash oson
bo'lishi uchun. **Diqqat:** foydalanuvchi to'g'ridan-to'g'ri XHamster havolasini qo'lda
yuborsa, bot hamon uni yuklab beradi (`QUALITY_FORMATS`/`_quality_ladder_for_url`dagi
XHamster-maxsus mantiq o'zgartirilmagan) — bu holda ham xuddi shu blur muammosi
uchraydi, foydalanuvchi buni bilishi kerak (lekin bu alohida so'ralmagan, shuning
uchun qo'lda yuborishni cheklash qo'shilmadi).

**Diagnostika uchun ishlatilgan buyruqlar (kelajakda kerak bo'lsa):**
```bash
# Formatlar ro'yxatini va acodec/height'ni ko'rish
./venv/bin/python3 -c "import yt_dlp; ... ydl.extract_info(url, download=False) ..."

# Bo'lak-bo'lak bitreytni solishtirish (masalan 0-125s va 125-250s)
ffmpeg -v error -i file.mp4 -t 125 -c copy -f mp4 -y before.mp4
ffmpeg -v error -ss 125 -i file.mp4 -t 125 -c copy -f mp4 -y after.mp4
stat -c%s before.mp4 after.mp4   # bayt/125/1000*8 = kbps

# Aniq kadrni solishtirish uchun rasm chiqarish
ffmpeg -y -v error -ss 180 -i file.mp4 -frames:v 1 frame_180s.jpg
```

## yt-dlp yangilanishi

`requirements.txt`da versiya qattiq belgilanmagan (`yt-dlp>=2024.1.1`) — saytlar tez-tez
o'zgargani uchun yt-dlp'ni tez-tez yangilab turish kerak:
```bash
cd /root/vps/projects/telegram/video-downloader
./venv/bin/pip install --upgrade yt-dlp
pm2 restart media-video-dl
```

@OXIRGI-ISH.md

## 2026-12-10: pm2 -> systemd + CPU byudjeti

- Bot endi pm2 da EMAS: `systemctl restart|status video-downloader`, loglar: `journalctl -u video-downloader -f`.
  (`pm2 restart media-video-dl` ishlamaydi - pm2 ro'yxatidan o'chirilgan; ikkalasini ham yoqmang, bitta token ikki marta polling qilolmaydi.)
- Unit fayllari nusxasi: `deploy/` (haqiqiysi /etc/systemd/system/). `videodl.slice`: CPUWeight=20, CPUQuota=150% -
  botning barcha bola jarayonlari (ffmpeg, yt-dlp, aria2c) shu byudjetda; anibla va boshqa loyihalarga tegmaydi.
- quality.py: dekod-xato va freeze tekshiruvi BITTA ffmpeg o'tishiga birlashtirildi (`-threads 1`, `-v level+info`);
  o'lchov: bir video uchun CPU vaqti ~-50..70%, hukmlar eski kod bilan bir xil (yaxshi/qotgan/buzilgan test fayllarida tasdiqlangan).
