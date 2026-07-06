from __future__ import annotations

import asyncio

from telethon import TelegramClient

from telepilot.config import Settings
from telepilot.logging import configure_logging


async def main() -> None:
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    settings.session_dir.mkdir(parents=True, exist_ok=True)

    user_client = TelegramClient(
        settings.user_session_path,
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )
    await user_client.start()
    me = await user_client.get_me()
    print(f"Logged in user session as {getattr(me, 'id', 'unknown')}")
    await user_client.disconnect()

    bot_client = TelegramClient(
        settings.bot_session_path,
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )
    await bot_client.start(bot_token=settings.approval_bot_token)
    bot = await bot_client.get_me()
    print(f"Validated approval bot as @{getattr(bot, 'username', 'unknown')}")
    await bot_client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
