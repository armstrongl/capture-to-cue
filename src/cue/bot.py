"""Telegram bot: day 1 handles capture and pause only.

Any text message from the owner goes to the inbox. Messages from other
chats are ignored, so a stranger who finds the bot cannot write to memory.
"""

import logging

from telegram import Update
from telegram.ext import Application, ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

from . import config
from .memory import Memory

log = logging.getLogger("cue")

HELP = (
    "Send me any text and I put it in your inbox.\n\n"
    "/pause stops all cues.\n"
    "/resume starts them again.\n"
    "/inbox shows how many items wait in the inbox."
)


def build(cfg: config.Config, memory: Memory) -> Application:
    app = ApplicationBuilder().token(cfg.bot_token).build()
    owner = filters.Chat(chat_id=cfg.owner_chat_id)

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(HELP)

    async def capture(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            memory.capture(update.effective_message.text)
        except Exception:
            log.exception("Capture failed")
            await update.effective_message.reply_text("I could not save that. Please send it again.")
            return
        # A short reply, so you know it is safe without reading more.
        await update.effective_message.reply_text("Got it.")

    async def pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        memory.set_paused(True)
        await update.effective_message.reply_text("Paused. No cues until you send /resume.")

    async def resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        memory.set_paused(False)
        await update.effective_message.reply_text("Resumed.")

    async def inbox(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        n = len(memory.inbox_items())
        await update.effective_message.reply_text(f"{n} item{'s' if n != 1 else ''} in the inbox.")

    app.add_handler(CommandHandler(["start", "help"], start, filters=owner))
    app.add_handler(CommandHandler("pause", pause, filters=owner))
    app.add_handler(CommandHandler("resume", resume, filters=owner))
    app.add_handler(CommandHandler("inbox", inbox, filters=owner))
    app.add_handler(MessageHandler(owner & filters.TEXT & ~filters.COMMAND, capture))
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config.load()
    memory = Memory(cfg.data_dir)
    log.info("Memory files at %s", cfg.data_dir)
    build(cfg, memory).run_polling()


if __name__ == "__main__":
    main()
