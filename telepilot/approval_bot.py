from __future__ import annotations

import html
import logging
from collections.abc import Awaitable, Callable

from telethon import Button, TelegramClient, events
from telethon.events import CallbackQuery, NewMessage

from telepilot.config import Settings
from telepilot.db import Database

logger = logging.getLogger(__name__)

ActionHandler = Callable[[str, int], Awaitable[None]]
EditHandler = Callable[[int, str], Awaitable[None]]


class ApprovalBot:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        action_handler: ActionHandler,
        edit_handler: EditHandler,
    ):
        self.settings = settings
        self.db = db
        self.client = TelegramClient(
            settings.bot_session_path,
            settings.telegram_api_id,
            settings.telegram_api_hash,
        )
        self._action_handler = action_handler
        self._edit_handler = edit_handler

    async def start(self) -> None:
        await self.client.start(bot_token=self.settings.approval_bot_token)
        self.client.add_event_handler(self._on_callback, events.CallbackQuery())
        self.client.add_event_handler(self._on_owner_message, events.NewMessage(incoming=True))
        logger.info("Approval bot started")

    async def send_draft(
        self,
        draft_id: int,
        sender_name: str | None,
        inbound_text: str,
        draft_text: str,
        need_human: bool = False,
    ) -> None:
        title = "NEED_HUMAN" if need_human else "Draft"
        body = (
            f"<b>{title} #{draft_id}</b>\n"
            f"<b>From:</b> {html.escape(sender_name or 'Unknown')}\n\n"
            f"<b>Message:</b>\n{html.escape(inbound_text)}\n\n"
            f"<b>Reply:</b>\n{html.escape(draft_text)}"
        )
        msg = await self.client.send_message(
            self.settings.owner_user_id,
            body,
            parse_mode="html",
            buttons=self._buttons(draft_id, disabled=need_human),
        )
        self.db.set_approval_message(draft_id, self.settings.owner_user_id, msg.id)

    async def update_draft_message(self, draft_id: int, note: str | None = None) -> None:
        row = self.db.draft_with_inbound(draft_id)
        if not row or not row["approval_message_id"]:
            return
        body = (
            f"<b>Draft #{draft_id}</b>"
            + (f"\n<b>Status:</b> {html.escape(note)}" if note else "")
            + f"\n<b>From:</b> {html.escape(row['sender_name'] or 'Unknown')}\n\n"
            f"<b>Message:</b>\n{html.escape(row['inbound_text'])}\n\n"
            f"<b>Reply:</b>\n{html.escape(row['draft_text'])}"
        )
        await self.client.edit_message(
            self.settings.owner_user_id,
            int(row["approval_message_id"]),
            body,
            parse_mode="html",
            buttons=self._buttons(draft_id),
        )

    async def mark_done(self, draft_id: int, status: str) -> None:
        row = self.db.draft_with_inbound(draft_id)
        if not row or not row["approval_message_id"]:
            return
        await self.client.edit_message(
            self.settings.owner_user_id,
            int(row["approval_message_id"]),
            f"Draft #{draft_id}: {status}",
            buttons=None,
        )

    async def _on_callback(self, event: CallbackQuery.Event) -> None:
        if event.sender_id != self.settings.owner_user_id:
            await event.answer("Unauthorized", alert=True)
            return
        data = event.data.decode("utf-8")
        try:
            action, raw_draft_id = data.split(":", 1)
            draft_id = int(raw_draft_id)
        except ValueError:
            await event.answer("Invalid action", alert=True)
            return

        await event.answer()
        await self._action_handler(action, draft_id)

    async def _on_owner_message(self, event: NewMessage.Event) -> None:
        if event.sender_id != self.settings.owner_user_id or not event.is_reply:
            return
        reply = await event.get_reply_message()
        if reply is None:
            return
        draft = self.db.draft_by_approval_message(reply.id)
        if draft is None or draft["status"] != "edit_requested":
            return
        text = event.raw_text.strip()
        if not text:
            return
        await self._edit_handler(int(draft["id"]), text)

    @staticmethod
    def _buttons(draft_id: int, disabled: bool = False) -> list[list[Button]]:
        if disabled:
            return [[Button.inline("Pause Contact", data=f"pause:{draft_id}")]]
        return [
            [
                Button.inline("Approve", data=f"approve:{draft_id}"),
                Button.inline("Reject", data=f"reject:{draft_id}"),
            ],
            [
                Button.inline("Edit", data=f"edit:{draft_id}"),
                Button.inline("Regenerate", data=f"regenerate:{draft_id}"),
            ],
            [Button.inline("Pause Contact", data=f"pause:{draft_id}")],
        ]
