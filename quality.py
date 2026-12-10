"""Video fayl sifatini tekshiruvchi mustaqil vosita.

Hech qanday yuklash/tarmoq/bot mantiqiga bog'liq emas — faqat diskdagi faylni
ffprobe/ffmpeg orqali tekshiradi. Boshqa modullardan import qilib (`check()`)
yoki CLI orqali (`python -m quality <fayl> [kutilgan_davomiylik_s]`) ishlatiladi.
"""
import json
import re
import subprocess
from typing import Optional, Tuple

PROBE_TIMEOUT = 30
DECODE_TIMEOUT = 300
FRAME_TIMEOUT = 60

MIN_WIDTH = 640
MAX_DURATION_DIFF = 3
MAX_DECODE_ERROR_LINES = 5
# 2026-12-08: 2.0 edi — amalda ko'p videoning boshida qisqa sarlavha-kadri (2-5s
# statik rasm) yoki oxirida tabiiy to'xtash bo'ladi, bular "buzilgan" emas.
# MAX_FREEZE_SEC oshirildi + FREEZE_EDGE_GRACE_SEC bilan boshi/oxiri e'tiborga
# olinmaydi (pastga, _check_decode_and_freeze'ga qarang).
MAX_FREEZE_SEC = 4.0
FREEZE_EDGE_GRACE_SEC = 15.0
MAX_BLUR_RATIO = 2.2

_NICE = ["nice", "-n", "10", "ionice", "-c3"]


def _ffprobe_streams(path: str) -> dict:
    cmd = _NICE + [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_streams", "-show_format", path,
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=PROBE_TIMEOUT)
    return json.loads(out.stdout or "{}")


def _check_decode_and_freeze(path: str, duration: float) -> Optional[str]:
    """Dekod xatolari va freeze'ni BITTA ffmpeg o'tishida tekshiradi.

    2026-12-10: avval ikki alohida to'liq dekod edi (CPU ~2x). Endi bitta o'tish,
    `-threads 1` / `-filter_threads 1` (ko'p threadli dekod sinxronizatsiya xarajati
    bilan jami CPU'ni oshirar edi; o'lchov: 11.8s -> 4.5s CPU, tezlik ham yaxshilandi).
    `-v level+info` har qatorga [error]/[info] darajasini yozadi, shu bilan xato
    qatorlari freeze qatorlaridan ajratiladi."""
    cmd = _NICE + [
        "ffmpeg", "-nostats", "-v", "level+info", "-threads", "1", "-filter_threads", "1",
        "-i", path, "-vf", "freezedetect=n=0.003:d=2", "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=DECODE_TIMEOUT)
    stderr = proc.stderr
    err_lines = [
        line for line in stderr.splitlines()
        if "[error]" in line or "[fatal]" in line or "[panic]" in line
    ]
    if len(err_lines) > MAX_DECODE_ERROR_LINES:
        return "dekod xatolari"

    # --- freeze: Videoning O'RTASIDA (boshi/oxiridan FREEZE_EDGE_GRACE_SEC'dan uzoqroqda)
    # sodir bo'lgan, MAX_FREEZE_SEC'dan uzunroq freeze bo'lsa "qotib qolgan" deb
    # rad etadi. Boshi/oxiridagi freeze (sarlavha-kadri, tabiiy tugash) chekka
    # deb hisoblanib, e'tiborga olinmaydi.
    if "freeze_start" not in stderr:
        return None

    starts = [float(m) for m in re.findall(r"freeze_start:\s*([\d.]+)", stderr)]
    durations = [float(m) for m in re.findall(r"freeze_duration:\s*([\d.]+)", stderr)]

    for i, start in enumerate(starts):
        near_edge = start < FREEZE_EDGE_GRACE_SEC or (
            duration > 0 and start > duration - FREEZE_EDGE_GRACE_SEC
        )
        if near_edge:
            continue
        if i < len(durations):
            if durations[i] > MAX_FREEZE_SEC:
                return "qotib qolgan"
        else:
            # freeze_duration yozilmagan (fayl freeze davomida tugagan), lekin
            # bu chekkada EMAS — demak video o'rtasida to'xtab qolgan va qayta
            # harakatlanmagan, bu haqiqatan nuqsonli.
            return "qotib qolgan"

    return None


def _frame_jpeg_size(path: str, ts: float) -> Optional[int]:
    """Berilgan soniyadagi kadrni JPEG sifatida chiqarib, bayt hajmini qaytaradi.

    `blurdetect` filtri bu serverdagi ffmpeg to'plamida yo'q (minimal build,
    `ffmpeg -filters` tasdiqlangan) — shuning uchun shu loyihaning o'z CLAUDE.md
    hujjatida XHamster blur nuqsonini aniqlashda ishlatilgan usul qo'llanildi:
    bir xil sifat (`-q:v 2`) bilan siqilgan kadrning fayl hajmi detal/aniqlik
    proksisi sifatida ishlatiladi — xira kadr kamroq yuqori chastotali detal
    saqlagani uchun bayt hajmi ham sezilarli kichik chiqadi.
    """
    cmd = _NICE + [
        "ffmpeg", "-v", "error", "-ss", f"{ts:.2f}", "-i", path,
        "-frames:v", "1", "-q:v", "2", "-f", "mjpeg", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=FRAME_TIMEOUT)
    return len(proc.stdout) if proc.stdout else None


def _check_blur(path: str, duration: float) -> Optional[str]:
    if duration <= 0:
        return None
    sizes = [_frame_jpeg_size(path, duration * frac) for frac in (0.1, 0.5, 0.9)]
    if any(s is None or s <= 0 for s in sizes):
        # kadr olib bo'lmadi (masalan juda qisqa video) — bu tekshiruv o'tkazib yuboriladi
        return None
    start, mid, end = sizes
    # hajm pasayishi = detal yo'qolishi = xiralashish (teskari nisbat, blurdetect'ning
    # "qiymat oshishi = xiralashish" semantikasiga mos natija beradi)
    if start / mid > MAX_BLUR_RATIO:
        return "xiralashgan"
    return None


def check(path: str, expected_duration: Optional[float] = None) -> Tuple[bool, str]:
    """Video faylni tekshiradi. (True, "OK") yoki (False, "<rad sababi>") qaytaradi."""
    try:
        data = _ffprobe_streams(path)
    except subprocess.TimeoutExpired:
        return False, "ffprobe timeout"
    except Exception as e:
        return False, f"ffprobe xato: {e}"

    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if video is None:
        return False, "video oqim yo'q"
    if int(video.get("width") or 0) < MIN_WIDTH:
        return False, "past aniqlik"
    if audio is None:
        return False, "audio yo'q"

    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    if expected_duration is not None and abs(duration - expected_duration) > MAX_DURATION_DIFF:
        return False, "davomiylik mos emas"

    try:
        reason = _check_decode_and_freeze(path, duration)
    except subprocess.TimeoutExpired:
        return False, "dekod timeout"
    if reason:
        return False, reason

    reason = _check_blur(path, duration)
    if reason:
        return False, reason

    return True, "OK"


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Foydalanish: python -m quality <fayl> [kutilgan_davomiylik_s]")
        sys.exit(2)

    file_path = sys.argv[1]
    expected = float(sys.argv[2]) if len(sys.argv) > 2 else None
    ok, reason = check(file_path, expected)
    if ok:
        print("OK")
        sys.exit(0)
    print(f"RAD: {reason}")
    sys.exit(1)
