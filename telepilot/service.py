from __future__ import annotations

import asyncio
import logging

from telethon import TelegramClient, events
from telethon.events import NewMessage
from telethon.tl.types import User

from telepilot.approval_bot import ApprovalBot
from telepilot.config import Settings
from telepilot.db import Database
from telepilot.ollama import OllamaClient
from telepilot.policies import evaluate_message
from telepilot.prompts import load_system_prompt

logger = logging.getLogger(__name__)


class TelePilotService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.settings.session_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(settings.database_path)
        self.system_prompt = load_system_prompt(settings.system_prompt_path)
        self.user_client = TelegramClient(
            settings.user_session_path,
            settings.telegram_api_id,
            settings.telegram_api_hash,
        )
        self.ollama = OllamaClient(
            settings.ollama_base_url,
            settings.ollama_model,
            settings.ollama_timeout_seconds,
            settings.max_reply_chars,
            self.system_prompt,
        )
        self.approval_bot = ApprovalBot(
            settings,
            self.db,
            action_handler=self.handle_approval_action,
            edit_handler=self.handle_edit_text,
        )
        for user_id in settings.whitelist_user_ids:
            self.db.set_contact_rule(user_id, "allowed", "env_whitelist")

    async def run(self) -> None:
        await self.user_client.start()
        await self.approval_bot.start()
        self.user_client.add_event_handler(self.on_private_message, events.NewMessage(incoming=True))
        logger.info("TelePilot is running in mode=%s", self.settings.mode)
        await asyncio.gather(
            self.user_client.run_until_disconnected(),
            self.approval_bot.client.run_until_disconnected(),
        )

    async def on_private_message(self, event: NewMessage.Event) -> None:
        if not event.is_private or not event.raw_text:
            return
        sender = await event.get_sender()
        if not isinstance(sender, User) or sender.bot:
            return
        sender_id = int(sender.id)
        if sender_id == self.settings.owner_user_id:
            return
        rule = self.db.contact_rule(sender_id)
        if rule == "paused":
            self._store_ignored(event, sender, "paused_contact")
            return
        if not self._is_allowed_sender(sender):
            self._store_ignored(event, sender, "unknown_or_not_whitelisted")
            return

        policy = evaluate_message(event.raw_text)
        inbound_id = self.db.add_inbound(
            event.message.id,
            sender_id,
            self._sender_name(sender),
            event.raw_text,
            policy.status,
            policy.reason,
        )
        if not policy.allowed:
            draft_id = self.db.add_draft(inbound_id, "NEED_HUMAN", "need_human", None)
            await self.approval_bot.send_draft(
                draft_id,
                self._sender_name(sender),
                event.raw_text,
                "NEED_HUMAN",
                need_human=True,
            )
            return

        try:
            draft_text = await self.ollama.generate_reply(
                event.raw_text,
                self._memory_context(sender_id),
            )
        except RuntimeError:
            draft_text = "NEED_HUMAN"
            status = "need_human"
        else:
            status = "pending"

        draft_id = self.db.add_draft(inbound_id, draft_text, status, self.settings.ollama_model)
        await self.approval_bot.send_draft(
            draft_id,
            self._sender_name(sender),
            event.raw_text,
            draft_text,
            need_human=status == "need_human",
        )

    async def handle_approval_action(self, action: str, draft_id: int) -> None:
        row = self.db.draft_with_inbound(draft_id)
        if row is None:
            return
        if action == "approve":
            await self._approve(draft_id)
        elif action == "reject":
            self.db.set_draft_status(draft_id, "rejected")
            self.db.add_decision(draft_id, "reject", self.settings.owner_user_id)
            await self.approval_bot.mark_done(draft_id, "rejected")
        elif action == "edit":
            self.db.set_draft_status(draft_id, "edit_requested")
            self.db.add_decision(draft_id, "edit_requested", self.settings.owner_user_id)
            await self.approval_bot.update_draft_message(draft_id, "reply with edited text")
        elif action == "regenerate":
            await self._regenerate(draft_id)
        elif action == "pause":
            self.db.set_contact_rule(int(row["sender_id"]), "paused", f"draft:{draft_id}")
            self.db.set_draft_status(draft_id, "paused_contact")
            self.db.add_decision(draft_id, "pause_contact", self.settings.owner_user_id)
            await self.approval_bot.mark_done(draft_id, "contact paused")

    async def handle_edit_text(self, draft_id: int, text: str) -> None:
        self.db.update_draft_text(draft_id, text[: self.settings.max_reply_chars], "pending")
        self.db.add_decision(draft_id, "edit", self.settings.owner_user_id)
        await self.approval_bot.update_draft_message(draft_id, "edited")

    async def _approve(self, draft_id: int) -> None:
        row = self.db.draft_with_inbound(draft_id)
        if row is None or row["draft_status"] in {"sent", "rejected", "need_human"}:
            return
        await self.user_client.send_message(int(row["sender_id"]), row["draft_text"])
        self._remember_approved_exchange(
            int(row["sender_id"]),
            row["inbound_text"],
            row["draft_text"],
        )
        self.db.set_draft_status(draft_id, "sent")
        self.db.add_decision(draft_id, "approve", self.settings.owner_user_id)
        await self.approval_bot.mark_done(draft_id, "sent")

    async def _regenerate(self, draft_id: int) -> None:
        row = self.db.draft_with_inbound(draft_id)
        if row is None:
            return
        try:
            new_text = await self.ollama.generate_reply(
                row["inbound_text"],
                self._memory_context(int(row["sender_id"])),
            )
            self.db.update_draft_text(draft_id, new_text, "pending")
            self.db.add_decision(draft_id, "regenerate", self.settings.owner_user_id)
            await self.approval_bot.update_draft_message(draft_id, "regenerated")
        except RuntimeError:
            self.db.set_draft_status(draft_id, "need_human")
            self.db.add_decision(draft_id, "regenerate_failed", self.settings.owner_user_id)
            await self.approval_bot.mark_done(draft_id, "NEED_HUMAN")

    def _store_ignored(self, event: NewMessage.Event, sender: User, reason: str) -> None:
        self.db.add_inbound(
            event.message.id,
            int(sender.id),
            self._sender_name(sender),
            event.raw_text or "",
            "ignored",
            reason,
        )

    def _is_allowed_sender(self, sender: User) -> bool:
        rule = self.db.contact_rule(int(sender.id))
        return (
            rule == "allowed"
            or bool(sender.contact)
            or int(sender.id) in self.settings.whitelist_user_ids
        )

    def _memory_context(self, chat_id: int) -> str | None:
        if not self.settings.memory_enabled:
            return None
        context = self.db.memory_context(
            chat_id,
            self.settings.memory_turns,
            self.settings.max_memory_chars,
        )
        return context or None

    def _remember_approved_exchange(self, chat_id: int, inbound_text: str, draft_text: str) -> None:
        if not self.settings.memory_enabled:
            return
        self.db.add_memory_event(chat_id, "user", inbound_text)
        self.db.add_memory_event(chat_id, "assistant", draft_text)

    @staticmethod
    def _sender_name(sender: User) -> str:
        parts = [sender.first_name or "", sender.last_name or ""]
        name = " ".join(part for part in parts if part).strip()
        return name or sender.username or str(sender.id)
