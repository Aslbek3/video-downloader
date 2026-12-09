## 2026-12-10 — MAX_CONCURRENT_DOWNLOADS 2 -> 1 (CPU 100%ga yetgani uchun)

- **Nima:** Foydalanuvchi "CPU 100% bo'lib ketgan" deb xabar berdi. `top` bilan
  tasdiqlandi: ikki `ffmpeg` jarayoni (sifat-tekshiruv, `quality._check_decode_errors`/
  `_check_freeze`) bir vaqtda 237% va 181% CPU yeb turgan edi — fill'ning qattiq
  "2 worker" dizayni sabab (shu payt "to'ldirish" ishlab turardi, nishon 800).
  `config.MAX_CONCURRENT_DOWNLOADS` standart qiymati 2'dan 1'ga tushirildi
  (`config.py`, `.env.example`, `.env`). `fill.py`'dagi qattiq `asyncio.gather(_worker,
  _worker)` endi `config.MAX_CONCURRENT_DOWNLOADS` sonidan worker yaratadi — ikki
  alohida tizim (asosiy navbat va fill) endi BITTA sozlama bilan boshqariladi.
- **Nega:** Boshqa botlar bilan umumiy VPS'da CPU 100%ga yetib, boshqa xizmatlarga
  ta'sir qilish xavfi bor edi (xuddi `anibla_bot` kabi, bitta video navbatda).
- **Qanday tekshirildi:** `top -bn1` o'zgarishdan OLDIN (ikki ffmpeg 237%+181%,
  `%Cpu(s) idle: 26.0`) va KEYIN (`idle: 94.1`) solishtirildi — CPU yuklamasi
  keskin pasaydi. `pm2 restart --update-env` keyin log: "Parallel yuklab olish: 1".
  Fill hozir faol ishlayotgani (nishon 800, 8-postda) tasdiqlangan holda, CPU
  muammosi FAVQULODDA deb topilib, darhol qayta ishga tushirildi (hisob saqlangan,
  foydalanuvchi "Boshlash"ni qayta bosishi kerak).
- **Diqqat (keyingi safar):** Agar kelajakda yana tezlik kerak bo'lib, parallel
  sonini oshirish so'ralsa — `.env`dagi `MAX_CONCURRENT_DOWNLOADS`ni o'zgartirish
  YETARLI (kod ikkisini ham shundan o'qiydi, alohida joy tahrirlash kerak emas).

## 2026-12-10 — Kanal sinxronizatsiyasi va yuklash timeout (ikki real xato)

- **Nima:**
  1. Foydalanuvchi "kanal uzib-ulanishda muammo, yangi kanal qolib eski
     uzilgan kanalga joylash davom etmoqda" deb xabar berdi. Sabab: `FILL_CHANNEL_IDS`
     va `STORAGE_CHANNEL_ID`/`RANDOM_POST_CHAT_ID` bir-biridan MUSTAQIL edi —
     panel orqali kanal almashtirilsa faqat ikkinchisi yangilanardi. `.env`da
     tasdiqlandi: `STORAGE_CHANNEL_ID=-1005919441706` (yangi), lekin
     `FILL_CHANNEL_IDS=-1005805542083` (eski, uzilgan) qolgan edi.
     `bot.py`'dagi `_persist_channel_id` endi `FILL_CHANNEL_IDS`ni ham bitta
     ulangan kanalga tenglashtiradi (hamma joyda, restart shart emas).
  2. Foydalanuvchi "hisobotda nechta yuklangani/qolgani aniq ko'rinmayapti,
     orqa fonda qolib ketish holatlari bo'lmoqda" dedi. Tekshirilganda:
     `fill.py`dagi `downloader.download()` chaqiruvida HECH QANDAY timeout
     yo'q edi (yt-dlp+aria2c sinxron bloklovchi chaqiruv, `run_in_executor`
     ichida). Bitta video tarmoq/server muammosida abadiy osilib qolsa,
     `asyncio.gather` orqali IKKI worker ham to'xtab, "to'ldirish tugadi/
     to'xtatildi" hisoboti HECH QACHON kelmasdi (chunki `_run()` finally bloki
     `gather()` qaytishini kutadi, u esa hech qachon qaytmaydi). Jonli
     tekshiruvda tasdiqlandi: pm2 loglarida oxirgi haqiqiy yozuvdan keyin
     ~30+ daqiqa to'liq jimlik, lekin jarayon "sleeping" (zombie emas) holatda.
     `FILL_DOWNLOAD_TIMEOUT_SEC=600` bilan `asyncio.wait_for` o'raldi (ikki
     joyda: asosiy yuklash va 700MB fallback qayta yuklash).
- **Nega:** Ikkisi ham real, foydalanuvchi tomonidan kuzatilgan nosozliklar edi.
- **Qanday tekshirildi:**
  1. `.env`ni qo'lda tekshirib nomuvofiqlik tasdiqlandi, tuzatildi, `config.FILL_CHANNEL_IDS`
     qayta import orqali to'g'ri qiymat ko'rsatdi.
  2. Soxta (abadiy `asyncio.sleep(3600)` qiladigan) `downloader.download` bilan
     `fill._download_with_fallback` chaqirildi — `FILL_DOWNLOAD_TIMEOUT_SEC=1`
     bilan tezda to'g'ri `DownloadError` ko'tarildi (osilib qolish aniqlandi).
  `ast.parse` + `pm2 restart --update-env` — `online`, xato yo'q, `config.FILL_CHANNEL_IDS`
  va `STORAGE_CHANNEL_ID` endi bir xil.
- **Diqqat (keyingi safar):**
  - Agar kelajakda `FILL_CHANNEL_IDS` qayta STORAGE_CHANNEL_ID'dan MUSTAQIL
    (masalan bir nechta turli kanalga) sozlanishi kerak bo'lsa — `_persist_channel_id`dagi
    avtomatik tenglashtirishni OLIB TASHLASH kerak bo'ladi (hozircha "bitta kanal
    hammaga" degan oddiy holat uchun mo'ljallangan).
  - `downloader.download()`ning o'zida HAMON timeout yo'q — `fill.py` buni
    o'z darajasida (`asyncio.wait_for`) hal qiladi, lekin bu faqat FILL yo'lini
    qamrab oladi. `bot.py`ning oddiy (`/random`, foydalanuvchi so'rovi) yuklash
    yo'lida xuddi shunday abadiy osilib qolish ehtimoli HAMON bor — hozircha
    so'ralmagan, lekin kelajakda shikoyat kelsa shu yerga qarang.
  - `asyncio.wait_for` timeout bo'lganda, `run_in_executor` ichidagi haqiqiy
    aria2c/ffmpeg jarayoni DARHOL o'ldirilmaydi (faqat asyncio darajasida
    "e'tiborsiz qolinadi") — kamdan-kam holda orfan subprocess fon rejimida
    davom etishi mumkin, o'zi tugaguncha. To'liq tuzatish uchun subprocess
    PID'ini kuzatib, timeout'da aniq `kill()` qilish kerak bo'ladi (hozircha
    qilinmadi, oddiy yechim bilan cheklandi).

## 2026-12-08 — fill.py postlagan videolar "qora ekran + 00:00" bo'lib ko'rinardi

- **Nima:** Foydalanuvchi kanaldagi videolar qora ekran va 00:00 davomiylik
  bilan ko'rinayotganini xabar qildi. `CLAUDE.md`dagi oldindan hujjatlashtirilgan
  "qora ekran + 00:00" muammosi (2026-07-27) ikki qismdan iborat edi: (1)
  `downloader.py`da `+faststart` (ALLAQACHON bor, fill ham shu funksiyadan
  foydalanadi), (2) `send_video`ga `duration`/`width`/`height`/`thumbnail`
  metadata'ni uzatish — FILL.PY YOZILGANDA SHU IKKINCHI QISM TUSHIB QOLGAN edi
  (`_send_with_retry` faqat `caption` bilan `bot.send_video()` chaqirardi).
  Tuzatildi — endi `bot.py`dagi asosiy oqim bilan bir xil to'liq metadata
  uzatiladi.
- **Nega:** `fill.py` yozilganda `bot.py`dagi mavjud `_download_worker`
  pattern'i to'liq nusxalanmagan, shu bitta joy (metadata) e'tibordan chetda
  qolgan.
- **Qanday tekshirildi:** `ast.parse` xatosiz. Tuzatish joylashtirilganda
  "to'ldirish" FAOL ishlayotgan edi (5/50) — kechiktirmay (har safar qora
  ekranli video qo'yilib ketmasligi uchun) qayta ishga tushirildi, hisob
  saqlanib qoldi (foydalanuvchi "Boshlash"ni qayta bosishi kerak).
  `pm2 restart` — `online`, xato yo'q.
- **Diqqat (keyingi safar):** Agar `bot.py`dagi asosiy oqimga yana o'zgartirish
  kiritilsa (masalan yangi metadata maydoni qo'shilsa), `fill.py`dagi
  `_send_with_retry`ni ham moslashtirishni unutmang — ikkisi alohida
  `send_video` chaqiruviga ega, avtomatik sinxronlanmaydi.

## 2026-12-08 — "Rad foizi yuqori" sababi topildi: freeze-tekshiruv haddan tashqari qattiq edi

- **Nima:** Foydalanuvchi "⚠️ Rad foizi yuqori" xabarini olgach, nega ekanini
  so'radi. `downloads.log`dagi oxirgi ~26 ta "rad etildi" yozuvi tahlil qilindi:
  ~46%i "qotib qolgan" (freeze), ~38%i "past aniqlik" sababli edi.
  - **"past aniqlik"** (width<640) — haqiqiy, to'g'ri rad: tekshirilgan namunada
    (540x360) manba videoning o'zi past aniqlikda ekan (NoodleMagazine'da
    "720p" so'ralsa ham, manbada undan yuqori yo'q bo'lsa past qaytadi) — BU
    TUZATILMADI, chunki check o'zi to'g'ri ishlayapti.
  - **"qotib qolgan"** — HAQIQIY FALSE-POSITIVE manbasi topildi. Ikki real
    faylda ffmpeg `freezedetect` xom natijasi qo'lda tekshirildi: deyarli
    har doim (1) videoning BOSHIDA 2-5s statik sarlavha-kadri (intro) yoki
    (2) OXIRIDA tabiiy to'xtash (fade-out, `freeze_duration` yozilmasdan fayl
    tugashi) sabab bo'lgan — bu ikkisi HAM buzilish belgisi emas, deyarli
    HAR QANDAY videoda uchraydigan normal holat. Eski kod har qanday
    freeze_start'ni (chekkada bo'lsa ham) shubhali deb hisoblardi.
  - `quality._check_freeze`: `FREEZE_EDGE_GRACE_SEC=15` qo'shildi — videoning
    boshi/oxiridan shuncha ichkarida bo'lgan freeze endi E'TIBORGA OLINMAYDI,
    faqat O'RTADA sodir bo'lgan (haqiqatan nuqsonli) freeze rad etadi.
    `MAX_FREEZE_SEC` 2.0'dan 4.0'ga oshirildi (qisqa sahna-o'zgarishi/kam
    harakatli lahzalar ham false-positive bermasin).
- **Qanday tekshirildi:** 2 ta real "qotib qolgan" deb rad etilgan URL qayta
  yuklab olindi (`downloader.download`), xom `ffmpeg -vf freezedetect=...`
  natijasi qo'lda o'qildi — ikkisida ham freeze boshi/oxirida ekani
  tasdiqlandi. Tuzatishdan keyin bitta real faylda `python -m quality` orqali
  qayta tekshirildi — avval rad bo'lgan fayl endi "OK" chiqdi. `pm2 restart`
  (fill ishlamayotganini oldin tasdiqlab) — `online`, xato yo'q.
- **Diqqat (keyingi safar):** Agar "rad foizi" yana ko'tarilib ketsa — AVVAL
  `downloads.log`dan "rad etildi" sabablarini sanab (`grep "rad etildi"`),
  qaysi sabab ustunlik qilayotganini aniqlang, keyin SHU sababning haqiqiy
  video(lar)ini qayta yuklab, qo'lda tekshiring (taxmin qilmang) — xuddi shu
  usul bilan "past aniqlik" HAQIQIY (tuzatilmaydi), "qotib qolgan" esa
  FALSE-POSITIVE (tuzatildi) ekani aniqlandi.

## 2026-12-08 — Umumiy xato tekshiruvi: downloader.py None-qaytarish, log shovqini

- **Nima:** Foydalanuvchi "xatoliklar bormi tekshir" deb so'rashi bilan `pm2 logs`
  to'liq tarixi (400 qator) tekshirildi, 2 muammo topildi:
  1. **Haqiqiy, ko'rinadigan buzilish:** `downloader.extract_info()` (yt-dlp) ba'zan
     xato tashlamasdan `None` qaytargan — `bot.py`dagi `handle_text`,
     `_pick_random_candidate`, `_pick_tag_candidate` (uchtasi ham) keyin
     `downloader.is_live(info)` chaqirganda `info.get(...)` → `AttributeError:
     'NoneType' object has no attribute 'get'` bilan yiqilardi. Foydalanuvchi
     uchun natija: "🔎 Havola tekshirilmoqda..." xabari holida qolib ketadi,
     hech qanday javob kelmaydi. **Bu downloader.py'da tuzatildi** — avvalgi
     ko'rsatmada "downloader.py'ni o'zgartirma" deyilgan edi (fill qurish
     vazifasida), shuning uchun AVVAL foydalanuvchidan tasdiq so'raldi, "ha"
     deyilgandan keyin tuzatildi: `extract_info` endi `None` qaytarsa o'rniga
     tushunarli `DownloadError` ko'taradi (hamma chaqiruvchida allaqachon
     ushlanadi, qo'shimcha o'zgarish kerak emas).
  2. **Zararsiz, lekin chalkashtiruvchi log shovqini:** `panel._edit` va
     `fill._render_and_edit` — admin bir xil ekranni qayta bossa (masalan
     "🔄 Yangilash" mazmuni o'zgarmaganda), Telegram "message is not modified"
     deb `TelegramBadRequest` qaytaradi, bu kod ichida `ERROR` sifatida
     loglanardi — haqiqiy xato emas. Endi bu aniq xabar matni tekshirilib,
     loglanmaydi, faqat BOSHQA (haqiqiy) tahrirlash xatolari loglanadi.
  - **Bonus topilma (xato emas, tasdiq):** `fill_state.sqlite3`dan ko'rindi —
    oldingi "to'ldirish" (nishon 100) rad-foiz xavfsizlik mexanizmi orqali
    25/100da to'g'ri avtomatik to'xtagan ekan (ketma-ket 14+/20 rad bo'lgani
    uchun) — bu BUG emas, 2026-12-08'da qo'shilgan xavfsizlik funksiyasi
    aynan mo'ljallangandek ishlagan.
- **Qanday tekshirildi:** `grep -n "Traceback\|AttributeError"` orqali pm2
  loglarining 400 qatori tahlil qilindi, har bir traceback aniq fayl/qatorgacha
  kuzatildi. Tuzatishdan keyin `ast.parse` + `pm2 restart` — `online`, xato yo'q.
  Qayta ishga tushirishdan oldin `fill`ning hozir ishlamayotgani (oxirgi faoliyat
  5+ soat oldin) tasdiqlandi — endi qoidaga rioya qilindi.
- **Diqqat (keyingi safar):** `handle_text`, `_pick_random_candidate`,
  `_pick_tag_candidate` uchtasi ham `downloader.extract_info`ga tayanadi — agar
  kelajakda yangi joy shu funksiyani chaqirsa, endi `None` qaytarish haqida
  qayg'urish shart emas (hamisha `DownloadError` yoki haqiqiy `dict`).

## 2026-12-08 — "To'ldirish tugadi" xabari aniqlashtirildi (bot restart bilan aralashmasin)

- **Nima:** Foydalanuvchi "to'ldirish tugadi dedi, lekin kanalda bitta ham video
  yo'q (u ham /random'dan)" deb xabar berdi. Sabab: Claude kod deploy qilish uchun
  `pm2 restart media-video-dl` qilgan payt(lar)da, foydalanuvchi "▶️ Boshlash"
  bosib "to'ldirish"ni ishga tushirgan edi — restart jarayonni `asyncio.CancelledError`
  bilan o'rtada uzib qo'ydi, lekin `_run()`ning `finally` bloki baribir ishlab,
  "📦 To'ldirish tugadi" deb yozardi — aslida majburan to'xtatilgan, tabiiy
  tugamagan edi. Bu IKKI MARTA takrorlandi (bir xil sababdan).
  `fill._run()`ga `asyncio.CancelledError`ni alohida ushlovchi blok qo'shildi —
  endi shu holatda xabar "⚠️ To'ldirish TO'XTATILDI (bot qayta ishga tushirildi —
  nishon/hisob saqlangan)" deb aniq chiqadi, "tugadi" bilan aralashmaydi.
- **Nega:** Xabar matni ikki butunlay boshqa holatni ("nishonga yetib tugadi" va
  "majburan uzildi") bir xil so'z bilan ifodalagani uchun foydalanuvchi
  chalkashib qoldi.
- **Qanday tekshirildi:** `_worker`ni soxta (abadiy kutadigan) funksiya bilan
  almashtirib, `_run` task'ini qo'lda `.cancel()` qilib sinadim — adminga
  yuborilgan (soxta) xabar aynan "TO'XTATILDI (bot qayta ishga tushirildi)"
  matni bilan chiqdi. `pm2 restart` — `online`, xato yo'q.
- **Diqqat (keyingi safar — BU ENG MUHIMI):** Kod o'zgartirib `pm2 restart
  media-video-dl` qilishdan OLDIN, agar fill ishlayotgan bo'lishi mumkin bo'lsa —
  avval `fill._is_running()`ni tekshir (yoki foydalanuvchidan so'ra). Xotiraga
  ham yozildi: `/root/.claude/projects/-root-bot/memory/feedback_pm2_restart_active_jobs.md`.

## 2026-12-08 — Kanalga alohida rasm/photo post qilish o'chirildi (STORAGE_CHANNEL_ID oqimida)

- **Nima:** Foydalanuvchi FILL_CHANNEL_IDS va STORAGE_CHANNEL_ID'ni bir xil kanalga
  (`-1005805542083`) tenglashtirgach, oddiy yuklab olish oqimi (`_download_worker`,
  `/random`/foydalanuvchi so'rovi/auto-fetch) videodan tashqari ALOHIDA bitta rasm
  (thumbnail) ham postlayotgani ma'lum bo'ldi — `fill.py` bunday qilmaydi, endi
  ikkisi mos keldi. `bot.py`da `sent_photo = await bot.send_photo(...)` chaqiruvi
  o'chirildi, `sent_photo = None` qoldirildi (pastdagi `copy_message`/`cache_db.save`
  kodi o'zgarishsiz — ular allaqachon `sent_photo is None` holatini to'g'ri
  boshqarardi).
- **Nega:** Foydalanuvchi so'radi — "hozirda keraksiz".
- **Qanday tekshirildi:** `ast.parse` + `import bot` xatosiz, `pm2 restart` — `online`,
  xato logida yangi xato yo'q.
- **Diqqat (keyingi safar):** Agar rasm-post qayta kerak bo'lsa — git tarixidan
  (`git log -p -- bot.py`, ushbu commitdan OLDINGI versiya) qatorni qaytarish
  kifoya, mantiq butunlay saqlanib qolgan (faqat bitta chaqiruv olib tashlangan).

## 2026-12-08 — MIN_DURATION_SEC 480 -> 120 (/random "mos video topilmadi" bilan yiqilib qolgan)

- **Nima:** Foydalanuvchi real botda "❌ Mos video topilmadi (live yoki juda uzun
  bo'lib chiqdi)" xabarini oldi. Tekshirilganda: manbadagi (NoodleMagazine) videolarning
  ~50%i 480 soniyadan, lekin faqat ~10%i 120 soniyadan qisqa ekani aniqlandi.
  `_pick_random_candidate` 5 marta urinadi — 50% rad bilan ko'p hollarda 5 urinishning
  hammasi muvaffaqiyatsiz tugab, `/random` butunlay yiqilib qolardi. `bot.py`da
  `MIN_DURATION_SEC` 480'dan 120'ga tushirildi.
- **Nega:** Oldingi ishda `MIN_DURATION_SEC = 480` foydalanuvchi so'rovi bilan
  qo'shilgan edi, lekin bu qiymat manbaning haqiqiy kontent profiliga mos emas
  ekani amalda ko'rinib qoldi — nazariy to'g'ri talab, lekin noto'g'ri raqam bilan.
- **Qanday tekshirildi:** 10 ta tasodifiy URL'ning haqiqiy davomiyligi
  `downloader.extract_info` orqali olindi (46s, 262s, 524s, 408s, 129s, 579s, 516s,
  352s, 545s, 539s) — 480s chegarasida 5/10 (50%) rad, 120s chegarasida 1/10 (10%)
  rad. `pm2 restart` — `online`, xato yo'q.
- **Diqqat (keyingi safar):** Agar kelajakda yana shunga o'xshash "minimal/maksimal
  chegara" qo'shilsa — HAR DOIM avval manbadan haqiqiy namuna olib (`downloader.extract_info`
  bilan 8-10 ta URL) qiymatni tasdiqlang, faqat so'rovdagi raqamga ishonib
  qo'yib yubormang. Manba o'zgarsa (yangi provider qo'shilsa) bu qiymatni qayta
  tekshirish kerak bo'ladi.

## 2026-12-08 — fill.py: 720p->480p sifat zanjiri, 700MB fallback

- **Nima:**
  - `FILL_QUALITY` (bitta qiymat, "480p") -> `FILL_QUALITIES = ("720p", "480p")`.
    Yangi `_download_with_fallback(url)`: 720p'ni sinaydi, `downloader.DownloadError`
    bilan yiqilsa (masalan "format topilmadi") 480p'ga tushadi; ikkisi ham yiqilsa
    oxirgi xatoni qayta ko'taradi (`_process_one`dagi tashqi `except DownloadError`
    uni ushlab, worker keyingi nomzodga o'tadi).
  - `_process_one`: yuklangan fayl `FILL_SIZE_FALLBACK_MB` (700MB)dan katta chiqsa,
    zanjirdagi KEYINGI (pastroq) sifatga BIR MARTA qayta yuklanadi — eski katta fayl
    o'chiriladi, caption/log yangi (kichikroq) sifatga mos yangilanadi. Agar pastroq
    sifat ham bo'lmasa (allaqachon ro'yxatning oxiri) yoki qayta yuklash ham yiqilsa,
    dastlabki fayl bilan davom etiladi.
  - `_run_test` (Sinov) ham shu yangi yordamchidan foydalanadi (720p->480p zanjiri);
    700MB fallback FAQAT haqiqiy postlash oqimida (sinov hech narsa postlamaydi,
    hajm ahamiyatsiz).
- **Nega:** Foydalanuvchi so'rovi — bitta qattiq sifatga tayanish o'rniga, format
  topilmasa muqobil sifatga tushish, va haddan tashqari katta (lekin hali limitdan
  kichik) fayllarni kanalga yengilroq holda joylash.
- **Qanday tekshirildi:** `_download_with_fallback`ni soxta `downloader.download` bilan
  sinadim — (a) 720p yiqilib 480p muvaffaqiyatli bo'lgan holat, (b) ikkisi ham yiqilgan
  holat (to'g'ri xato ko'tarildi). To'liq `_process_one`ni soxta 800MB (720p) va 100MB
  (480p) fayllar bilan sinadim — 700MB'dan oshgani uchun avtomatik 480p'ga tushdi, eski
  800MB fayl o'chirildi, to'g'ri (480p) fayl "jo'natildi", caption `#480p` bilan chiqdi,
  `posted` hisobi 1ga oshdi, vaqtinchalik fayllar `finally`da tozalandi. `pm2 restart` —
  `online`, xato yo'q.
- **Diqqat (keyingi safar):** 700MB fallback FAQAT BIR MARTA ishlaydi (zanjirda
  keyingi sifat bo'lmasa yoki u ham yiqilsa — mavjud fayl bilan davom etiladi, cheksiz
  pastlab ketilmaydi).

## 2026-12-08 — fill.py mustahkamlandi (worker xavfsizligi, rad-foiz monitoring), sifat chegaralari sozlandi

- **Nima:**
  - `fill._process_one`: `_pick_candidate()` endi `try` blokining ICHIDA — avval
    tashqarida edi, xato chiqsa (masalan `bot_module` import muammosi) butun worker
    coroutine'i o'lib, `asyncio.gather` orqali ikkinchi worker ham to'xtab qolardi.
  - `fill.py`: rad-foiz oynasi qo'shildi (`_rad_window`, oxirgi 20 urinish) — agar
    shulardan 14+ si sifat/hajm bo'yicha rad etilsa (tizim xatosi emas), to'ldirish
    to'xtaydi va adminga "⚠️ Rad foizi yuqori" xabari ketadi. Har yangi "▶️ Boshlash"da
    oyna tozalanadi.
  - `quality._check_blur`: nisbat endi `start / mid` (avval `start / min(mid, end)`),
    chegara `MAX_BLUR_RATIO` 1.8 dan 2.2'ga oshirildi (kamroq noto'g'ri rad bo'lishi uchun).
  - `bot.py`: `MIN_DURATION_SEC = 480` qo'shildi, `_pick_random_candidate` endi juda
    qisqa (8 daqiqadan kam) nomzodlarni ham rad etadi (avval faqat `MAX_DURATION_SEC`
    tekshirilardi). `_pick_tag_candidate`ga ATAYLAB tegilmadi (so'ralmagan).
- **Nega:** fill.py birinchi versiyasi yozilgandan keyin foydalanuvchi qo'shimcha
  mustahkamlash so'radi — worker bitta kutilmagan xatodan butunlay to'xtab qolmasin,
  va manba vaqtincha sifatsiz video bera boshlasa (masalan hammasi xira/qisqa chiqsa)
  nishonga yetguncha behuda urinib yotmasdan erta to'xtasin.
- **Qanday tekshirildi:** `_pick_candidate`ni qo'lda xato tashlaydigan qilib almashtirib
  `_process_one` chaqirildi — worker yiqilmadi, `consecutive_errors` 1ga oshdi, xato
  logga yozildi. `_record_rad_outcome`ni 14/20 `True` bilan 20 marta chaqirib —
  `stop_event` to'g'ri o'rnatildi, admin xabari to'g'ri matn bilan "yuborildi"
  (soxta bot orqali), oyna tozalandi. `ast.parse` + `import bot, fill, quality` —
  barchasi xatosiz yuklandi. `pm2 restart media-video-dl` — `online`, xato yo'q.
- **Diqqat (keyingi safar):** Rad-foiz va ketma-ket-xato — IKKI ALOHIDA hisoblagich.
  Kanalga post qilishdagi xato yoki "nomzod topilmadi" rad-foiz oynasiga KIRMAYDI
  (faqat `consecutive_errors`ga), faqat quality.check/hajm bo'yicha rad SHU oynaga
  yoziladi. Agar kelajakda bu ikkisini birlashtirish kerak bo'lsa, buni ataylab
  ajratilganini unutmang.

## 2026-12-08 — Git tarixi tiklandi, o'zgarishlar GitHub'ga push qilindi

- **Nima:** `/srv/media/video-downloader`da `.git` yo'q edi (2026-10-29 migratsiyasida
  ko'chmagan), lekin loyihaning asl tarixi `github.com/Aslbek3/video-downloader`
  (`main` branch) da saqlanib qolgan ekan — oxirgi commit aynan shu ishdan oldingi
  holat ("panel.py qo'shildi, fill-loop qo'shilmadi") edi. Vaqtinchalik klon orqali
  farqlar tekshirildi (faqat men o'zgartirgan 7 fayl: `fill.py`, `bot.py`, `panel.py`,
  `config.py`, `.env.example`, `CLAUDE.md`, `OXIRGI-ISH.md` — boshqa hech narsa
  siljimagan), commit qilindi va push qilindi (`9391b9a..976ea6c`). Shundan keyin
  `/srv/media/video-downloader`ning o'ziga ham to'g'ri `.git` va `.gitignore`
  joylashtirildi — endi bu papka to'liq ishlaydigan git nusxasi.
- **Nega:** Foydalanuvchi "push" deb so'radi; aniqlashtirishda GitHub repo manzilini
  berdi. Repo bo'sh emasligi (eski commitlar bor ekani) aniqlandi — shuning uchun
  yangi, bog'liqsiz tarix boshlanmadi, mavjud tarixga ulandi.
- **Qanday tekshirildi:** `git ls-remote` orqali repo holati, vaqtinchalik klonda
  `diff` bilan fayl-ma-fayl solishtirish (faqat kutilgan 7 ta fayl farqli chiqdi),
  commit/push muvaffaqiyatli, `git status --ignored` orqali `.env`/`cookies.txt`/
  `*.sqlite3`/`venv/` hech biri commit qilinmagani tasdiqlandi.
- **Diqqat (keyingi safar):** GitHub push tokeni FAQAT `root`da (`/root/.git-credentials`).
  `media` userida yo'q. Shuning uchun git commit/push ishlarini root sifatida,
  to'g'ridan-to'g'ri `/srv/media/video-downloader` ichida bajaring (`sudo -u media`
  SHART EMAS — root fayllarga baribir kira oladi, faqat egalik `media:media` bo'lib qoladi).

## 2026-12-08 — "To'ldirish" (fill) funksiyasi qo'shildi, panel butunlay yiqiladigan xato tuzatildi

- **Nima:**
  - `fill.py` yangi fayl sifatida yozildi (loyihada avval UMUMAN yo'q edi — "tugmalar
    ishlamayapti" degan xabar aslida "fayl hali yozilmagan" degani ekan). Admin panelga
    kanal(lar)ni tasodifiy videolar bilan to'ldirish funksiyasi qo'shildi: nishon
    (50/100/250/500/Boshqa), Boshlash/To'xtatish, Sinov (3 ta, post qilmasdan),
    Hisobni noldan. Holat `fill_state.sqlite3`da saqlanadi (nishon, qo'yilgan son,
    ketma-ket xato, kanal round-robin indeksi, o'chirilgan kanallar).
  - `bot.py`: `fill.setup(dp)` `main()` ichida Dispatcher yaratilgandan keyin,
    BARCHA boshqa routerlardan OLDIN chaqiriladi (aks holda `panel.py`dagi
    `F.data.startswith("adm:")` umumiy handleri `adm:fill`ni yutib yuboradi).
    `handle_text`ga `fill.handle_pending_text()` tekshiruvi qo'shildi (nishon son
    kiritish uchun).
  - `panel.py`: bosh menyuga `[▶️ To'ldirish]` (`adm:fill`) tugmasi qo'shildi.
  - `config.py` / `.env.example`: `FILL_CHANNEL_IDS` (vergul bilan ajratilgan kanal
    ID ro'yxati) qo'shildi. **`.env`ga hali qo'shilmagan — admin o'zi kanal
    ID'larini qo'shishi kerak, aks holda "Boshlash" bosilganda "sozlanmagan"
    xabari chiqadi.**
  - **Muhim, alohida topilgan xato (fill bilan bog'liq emas, butun panelga tegishli):**
    `bot.py` pm2 orqali `python bot.py` deb ishga tushadi, shuning uchun u
    `__main__` nomi ostida yuklanadi. `panel.py`dagi `import bot as bot_module`
    (aylanma importdan qochish uchun funksiya ichida) shu sababli HAR SAFAR butun
    `bot.py`ni IKKINCHI marta, boshqa `router` obyekti bilan qayta bajarardi va
    `router.include_router(panel.router)` qatorida "Router is already attached"
    bilan yiqilardi — bu "🎲 Random", "🔌 Kanal ulash/uzish", "👥 Admin qo'shish/olib
    tashlash" tugmalarining HAMMASI jim-jimgina (botni yiqitmasdan, faqat log
    fayliga xato yozib) ishlamasligiga olib kelgan, muammo bu ish boshlanishidan
    OLDIN ham mavjud bo'lgan. `bot.py`ga `sys.modules.setdefault("bot",
    sys.modules[__name__])` qo'shib tuzatildi (shunday qilib keyingi
    `import bot as bot_module` qayta bajarilmasdan joriy modulni topadi).
- **Nega:** Admin "/fill tugmalari ishlamayapti" deb xabar berdi; diagnostika
  natijasida fayl umuman yo'q ekani aniqlandi. Qurilish davomida yuqoridagi
  aylanma-import xatosi ham aniqlanib, shu yerda tuzatildi (chunki `fill.py`ning
  o'zi ham xuddi shu `import bot as bot_module` andozasidan foydalanadi — tuzatilmasa
  "Sinov"/"Boshlash" ham xuddi shunday yiqilardi).
- **Qanday tekshirildi:**
  - `ast.parse` — barcha o'zgargan fayllar sintaksisi toza.
  - `import bot; import fill` — real `.env` bilan to'liq yuklanadi, xatosiz.
  - Callback filtrlari qo'lda sinaldi: `adm:fill` → faqat `fill.cb_open`ga tushadi,
    `adm:stats` kabi boshqalar `fill.router`da UMUMAN mos kelmaydi (demak
    `panel.py`ga xavfsiz o'tadi).
  - `fill._get_state/_set_state/_next_channel` sqlite mantiqi: nishon qo'yish,
    2 kanal round-robin, bitta kanal o'chirilganda qolgan birida davom etishi,
    hammasi o'chganda `None` qaytishi, hisobni noldan tozalash — hammasi alohida
    sinovda to'g'ri natija berdi.
  - `python bot.py`ni `__main__` sifatida simulyatsiya qilib (`runpy`), keyin
    `import bot as bot_module` chaqirildi — avval "Router is already attached"
    bilan yiqilardi, tuzatishdan keyin xatosiz o'tdi.
  - `pm2 restart media-video-dl` — jarayon `online`, xato logida YANGI yozuv
    yo'q (eski xato faqat tuzatishdan OLDINGI restartda qolgan).
  - `df -h`, `free -m`, `pm2 list` — normal, boshqa botlarga (media-anibla va h.k.)
    tegilmagan.
  - **Telegram'da tugmalarni haqiqiy bosib sinash QILINMADI** — buni admin o'zi
    botda tekshirishi kerak (`adm:fill` ochish, 🧪 Sinov, kichik nishon bilan
    ▶️ Boshlash).
- **Diqqat (keyingi safar):**
  - `FILL_CHANNEL_IDS` `.env`da BO'SH — "Boshlash" hozircha "sozlanmagan" deb
    rad etadi, toki admin kanal ID(lar)ini qo'shib qayta ishga tushirmaguncha
    (`.env` → `pm2 restart media-video-dl --update-env`).
  - Bu loyihada endi IKKINCHI marta `import <shu fayl nomi> as X` andozasi
    qo'shilsa (hozir faqat `bot` uchun), xuddi shu "ikkinchi marta qayta bajarilish"
    xatarini tekshirib ko'ring — `sys.modules.setdefault(...)` andozasi faqat
    "o'zi-o'zini import qiladigan, lekin skript sifatida ishga tushadigan" modul
    (ya'ni `bot.py`) uchun kerak, boshqa modullar (`config`, `downloader`, ...)
    hech qachon skript sifatida ishga tushmaydi, shuning uchun ularda bu xavf yo'q.
