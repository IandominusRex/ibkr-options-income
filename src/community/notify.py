"""The scan's one Telegram message: its own Bot, plain text, no ``src.notify`` import (the pattern
the news and value processes use). Goes to ``TELEGRAM_THREAD_COMMUNITY``, or the main chat when
that is empty. Never raises."""

from __future__ import annotations

import asyncio
import logging

from telegram import Bot

from src.common.config import get_config

log = logging.getLogger(__name__)


async def _send(token: str, chat: str, thread: int | None, text: str) -> None:
    async with Bot(token=token) as bot:
        await bot.send_message(chat_id=chat, text=text, message_thread_id=thread)


def send(text: str) -> bool:
    secrets = get_config().secrets
    if not secrets.telegram_bot_token or not secrets.telegram_chat_id:
        log.warning("community: Telegram is not configured; the summary was not sent")
        return False
    thread = secrets.telegram_thread_community.strip()
    try:
        asyncio.run(
            _send(
                secrets.telegram_bot_token,
                secrets.telegram_chat_id,
                int(thread) if thread.isdigit() else None,
                text[:4000],
            )
        )
    except Exception:  # noqa: BLE001 - the report on disk is the record
        # the traceback could carry the bot token in a URL: log the type only
        log.error("community: the Telegram summary could not be sent")
        return False
    return True
