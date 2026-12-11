"""Telegram bot: capture (day 1) and choose (day 2).

Any text message from the owner goes to the inbox. Messages from other
chats are ignored, so a stranger who finds the bot cannot write to memory.
"""

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from . import choose, config, llm
from .memory import Memory
from .tasks import NOW_LIMIT, NowListFull, TaskStore

log = logging.getLogger("cue")

HELP = (
    "Send me any text and I put it in your inbox.\n\n"
    "/brief sorts the inbox and shows up to 3 tasks to pick from.\n"
    "/now shows your \"Now\" list.\n"
    "/pause stops all cues. /resume starts them again.\n"
    "/inbox shows how many items wait in the inbox."
)


def brief_keyboard(candidates) -> InlineKeyboardMarkup:
    row = [InlineKeyboardButton(str(n), callback_data=f"pick:{t.id}") for n, t in enumerate(candidates, 1)]
    return InlineKeyboardMarkup([row, [InlineKeyboardButton("Not today", callback_data="skip")]])


def build(cfg: config.Config, memory: Memory, client=None) -> Application:
    app = ApplicationBuilder().token(cfg.bot_token).build()
    owner = filters.Chat(chat_id=cfg.owner_chat_id)
    store = TaskStore(memory)
    budget = llm.TokenBudget(memory.root / "usage.json", cfg.daily_token_cap)

    async def send_brief(chat_id: int, bot) -> None:
        added, kept, how = choose.process_inbox(memory, store, client, budget)
        candidates = store.brief_candidates()
        text = choose.brief_text(candidates)
        if how == "fallback" and added:
            text += "\n\n(I could not reach the LLM, so new tasks have no first step yet.)"
        markup = brief_keyboard(candidates) if candidates else None
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=markup)
        memory.log("brief_sent", tasks=[t.id for t in candidates])
        memory.commit("Brief sent")

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(HELP)

    async def capture(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            memory.capture(update.effective_message.text)
        except Exception:
            log.exception("Capture failed")
            await update.effective_message.reply_text("I could not save that. Please send it again.")
            return
        await update.effective_message.reply_text("Got it.")

    async def brief(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await send_brief(update.effective_chat.id, context.bot)

    async def now(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        tasks = store.now_list()
        if not tasks:
            await update.effective_message.reply_text("Your \"Now\" list is empty. Send /brief to pick a task.")
            return
        body = "\n".join(choose.format_task(n, t) for n, t in enumerate(tasks, 1))
        await update.effective_message.reply_text(f"Now ({len(tasks)} of {NOW_LIMIT}):\n\n{body}")

    async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        # Button presses do not pass through the chat filter, so check the owner here.
        if update.effective_chat is None or update.effective_chat.id != cfg.owner_chat_id:
            return
        await query.answer()
        if query.data == "skip":
            memory.log("brief_skip")
            memory.commit("Brief skipped")
            await query.edit_message_text("OK. Nothing today. That is fine.")
            return
        task_id = int(query.data.split(":", 1)[1])
        try:
            task = store.pick(task_id)
        except KeyError:
            await query.edit_message_text("I could not find that task. Send /brief again.")
            return
        except NowListFull:
            await query.edit_message_text(
                f"Your \"Now\" list already has {NOW_LIMIT} tasks. Finish or drop one first. Send /now to see them."
            )
            return
        step = f"\nFirst step: {task.first_step}" if task.first_step else ""
        await query.edit_message_text(f"Picked: {task.title}{step}")

    async def pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        memory.set_paused(True)
        await update.effective_message.reply_text("Paused. No cues until you send /resume.")

    async def resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        memory.set_paused(False)
        await update.effective_message.reply_text("Resumed.")

    async def inbox(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        n = len(memory.inbox_items())
        await update.effective_message.reply_text(f"{n} item{'s' if n != 1 else ''} in the inbox.")

    async def morning(context: ContextTypes.DEFAULT_TYPE) -> None:
        if memory.paused:
            memory.log("brief_skipped_paused")
            return
        await send_brief(cfg.owner_chat_id, context.bot)

    app.add_handler(CommandHandler(["start", "help"], start, filters=owner))
    app.add_handler(CommandHandler("brief", brief, filters=owner))
    app.add_handler(CommandHandler("now", now, filters=owner))
    app.add_handler(CommandHandler("pause", pause, filters=owner))
    app.add_handler(CommandHandler("resume", resume, filters=owner))
    app.add_handler(CommandHandler("inbox", inbox, filters=owner))
    app.add_handler(MessageHandler(owner & filters.TEXT & ~filters.COMMAND, capture))
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^(pick:\d+|skip)$"))
    app.job_queue.run_daily(morning, time=cfg.morning_time, name="morning_brief")
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cfg = config.load()
    memory = Memory(cfg.data_dir)
    client = None
    if cfg.anthropic_api_key:
        import anthropic

        client = anthropic.Anthropic(api_key=cfg.anthropic_api_key)
    log.info("Memory files at %s. LLM %s.", cfg.data_dir, "on" if client else "off")
    build(cfg, memory, client).run_polling()


if __name__ == "__main__":
    main()
