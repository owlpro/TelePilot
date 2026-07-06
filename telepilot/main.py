from __future__ import annotations

import asyncio

from telepilot.config import Settings
from telepilot.logging import configure_logging
from telepilot.service import TelePilotService


async def async_main() -> None:
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    service = TelePilotService(settings)
    await service.run()


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
