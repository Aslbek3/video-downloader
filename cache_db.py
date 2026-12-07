import sqlite3
from typing import Optional

import config

_conn = sqlite3.connect(config.CACHE_DB_PATH, check_same_thread=False)
_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS cache (
        url TEXT NOT NULL,
        quality TEXT NOT NULL,
        video_msg_id INTEGER NOT NULL,
        photo_msg_id INTEGER,
        PRIMARY KEY (url, quality)
    )
    """
)
_conn.commit()

# random_seen (qaysi URL /random orqali allaqachon ko'rsatilgani) — ilgari
# "video-downloader-2" nomli ikkinchi bot nusxasi bilan umumiy foydalanish uchun
# qat'iy yo'lda saqlangan edi, lekin bu ikkinchi bot hech qachon amalda qurilmagan
# (CLAUDE.md, "Holat eslatmasi" bo'limi) — shuning uchun endi botning o'z papkasida,
# nisbiy yo'lda saqlanadi.
SHARED_RANDOM_SEEN_DB_PATH = "shared_random_seen.sqlite3"
_shared_conn = sqlite3.connect(SHARED_RANDOM_SEEN_DB_PATH, check_same_thread=False)
_shared_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS random_seen (
        url TEXT PRIMARY KEY,
        seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """
)
_shared_conn.commit()


def get(url: str, quality: str) -> Optional[tuple[int, Optional[int]]]:
    row = _conn.execute(
        "SELECT video_msg_id, photo_msg_id FROM cache WHERE url = ? AND quality = ?",
        (url, quality),
    ).fetchone()
    return (row[0], row[1]) if row else None


def save(url: str, quality: str, video_msg_id: int, photo_msg_id: Optional[int]) -> None:
    _conn.execute(
        "INSERT OR REPLACE INTO cache (url, quality, video_msg_id, photo_msg_id) VALUES (?, ?, ?, ?)",
        (url, quality, video_msg_id, photo_msg_id),
    )
    _conn.commit()


def delete(url: str, quality: str) -> None:
    _conn.execute("DELETE FROM cache WHERE url = ? AND quality = ?", (url, quality))
    _conn.commit()


def is_random_seen(url: str) -> bool:
    row = _shared_conn.execute("SELECT 1 FROM random_seen WHERE url = ?", (url,)).fetchone()
    return row is not None


def mark_random_seen(url: str) -> None:
    _shared_conn.execute("INSERT OR IGNORE INTO random_seen (url) VALUES (?)", (url,))
    _shared_conn.commit()


def clear_random_seen() -> None:
    _shared_conn.execute("DELETE FROM random_seen")
    _shared_conn.commit()


# Admin boshqaruv paneli — bitta xabar qayta tahrirlanadi, restartdan keyin ham
# o'sha xabarga qaytish uchun uning message_id'si shu yerda saqlanadi.
_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS panel_state (
        admin_id INTEGER PRIMARY KEY,
        msg_id INTEGER NOT NULL
    )
    """
)
_conn.commit()


def get_panel_msg_id(admin_id: int) -> Optional[int]:
    row = _conn.execute("SELECT msg_id FROM panel_state WHERE admin_id = ?", (admin_id,)).fetchone()
    return row[0] if row else None


def set_panel_msg_id(admin_id: int, msg_id: int) -> None:
    _conn.execute(
        "INSERT OR REPLACE INTO panel_state (admin_id, msg_id) VALUES (?, ?)", (admin_id, msg_id)
    )
    _conn.commit()
