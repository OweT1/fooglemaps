import asyncio
from commons.logger import logger

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from telepromos.models import Deal, TelegramUser

from .bot import TelePromosBot, get_bot

_PER_MESSAGE = 5
_SEND_DELAY_SECONDS = 0.15


async def notify_new_deals(
    session: AsyncSession,
    new_deals: list[Deal],
    bot: TelePromosBot | None = None,
) -> int:
    bot = bot or get_bot()
    if not new_deals:
        return 0

    result = await session.execute(
        select(TelegramUser).where(
            TelegramUser.notify_enabled.is_(True),
            TelegramUser.chat_id.is_not(None),
        )
    )
    recipients = result.scalars().all()
    if not recipients:
        logger.debug("No telegram recipients, skipping deal notifications")
        return 0

    chunks = [
        new_deals[i:i + _PER_MESSAGE]
        for i in range(0, len(new_deals), _PER_MESSAGE)
    ]
    total_messages = len(chunks)

    sent = 0
    notified_chat_ids = set()
    for index, chunk in enumerate(chunks, start=1):
        lines = []
        for deal in chunk:
            line = f"- {deal.title} — {deal.venue_name}"
            if deal.valid_until:
                line += f" (until {deal.valid_until.date().isoformat()})"
            lines.append(line)
        suffix = f" ({index}/{total_messages})" if total_messages > 1 else ""
        text = f"{len(new_deals)} new deal(s) found{suffix}:\n" + "\n".join(lines)

        for user in recipients:
            chat_id = user.chat_id
            if chat_id is not None and await bot.send_message(
                chat_id, text, reply_markup=bot.app_reply_markup()
            ):
                sent += 1
                notified_chat_ids.add(chat_id)
            await asyncio.sleep(_SEND_DELAY_SECONDS)

    logger.info(
        "Sent {} deal notification message(s) to {} recipient(s)",
        sent,
        len(notified_chat_ids),
    )
    return sent