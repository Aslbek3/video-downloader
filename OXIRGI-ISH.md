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
