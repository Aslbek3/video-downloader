from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def quality_markup(url_key: str) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="🎬 360p (tavsiya etiladi)", callback_data=f"dl:360p:{url_key}")],
        [
            InlineKeyboardButton(text="🎬 720p", callback_data=f"dl:720p:{url_key}"),
            InlineKeyboardButton(text="🎬 480p", callback_data=f"dl:480p:{url_key}"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)
