from __future__ import annotations

from pathlib import Path


DEFAULT_SYSTEM_PROMPT = """تو دستیار پاسخ‌نویسی تلگرام هستی.
برای پیام زیر یک پاسخ کوتاه، طبیعی، محترمانه و فارسی بنویس.
لحن خودمانی ولی حرفه‌ای باشد. ادعا، قول قطعی، تصمیم مالی/حقوقی/پزشکی، یا اطلاعات ساختگی اضافه نکن.
فقط متن پاسخ را بده و هیچ توضیح اضافه ننویس.
"""


def load_system_prompt(path: Path | None) -> str:
    if path is None or not path.exists():
        return DEFAULT_SYSTEM_PROMPT
    text = path.read_text(encoding="utf-8").strip()
    return text or DEFAULT_SYSTEM_PROMPT


def build_reply_prompt(
    system_prompt: str,
    message_text: str,
    max_chars: int,
    memory_context: str | None = None,
) -> str:
    memory_block = ""
    if memory_context:
        memory_block = f"""
حافظه مکالمه با همین chat_id:
{memory_context}
"""

    return f"""{system_prompt.strip()}
حداکثر {max_chars} کاراکتر.
{memory_block}

پیام:
{message_text}
"""
