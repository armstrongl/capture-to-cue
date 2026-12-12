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

from datetime import datetime, timezone

from . import choose, config, llm
from .cue import START_OPTIONS, Cues, cue_text, start_label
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
    cues = Cues(memory, store)

    def cue_keyboard(task_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("Done", callback_data=f"cue:done:{task_id}"),
                    InlineKeyboardButton("Snooze 15 min", callback_data=f"cue:snooze:{task_id}"),
                    InlineKeyboardButton("Not today", callback_data=f"cue:not_today:{task_id}"),
                ]
            ]
        )

    def plan_cue_job(when) -> None:
        for job in app.job_queue.get_jobs_by_name("cue"):
            job.schedule_removal()
        app.job_queue.run_once(send_cue, when=when, name="cue")

    async def send_cue(context: ContextTypes.DEFAULT_TYPE) -> None:
        action, task, late = cues.due_action()
        if action == "paused":
            memory.log("cue_skipped_paused", task=task.id)
            cues.clear()
            memory.commit("Cue skipped while paused")
        elif action == "missed":
            # The Mac slept or the bot was off. A cue hours late does more harm than good.
            cues.mark_missed(task.id, late)
        elif action == "send":
            await context.bot.send_message(
                chat_id=cfg.owner_chat_id, text=cue_text(task), reply_markup=cue_keyboard(task.id)
            )
            cues.mark_sent(task.id, late)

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
        if query.data.startswith("when:"):
            await on_when(query, query.data)
            return
        if query.data.startswith("cue:"):
            await on_cue(query, query.data)
            return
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
        row = [InlineKeyboardButton(start_label(m), callback_data=f"when:{task.id}:{m}") for m in START_OPTIONS]
        await query.edit_message_text(
            f"Picked: {task.title}{step}\n\nWhen do you want to start?", reply_markup=InlineKeyboardMarkup([row])
        )

    async def on_when(query, data: str) -> None:
        _, task_id, minutes = data.split(":")
        task_id, minutes = int(task_id), int(minutes)
        task = store.get(task_id)
        if task is None or task.status != "now":
            await query.edit_message_text("That task is no longer in \"Now\". Send /brief again.")
            return
        at = cues.schedule(task_id, minutes)
        plan_cue_job(at)
        if minutes == 0:
            await query.edit_message_text(f"Picked: {task.title}")
        else:
            local = at.astimezone(cfg.tz).strftime("%H:%M")
            await query.edit_message_text(f"Picked: {task.title}\nI will nudge you at {local}.")

    async def on_cue(query, data: str) -> None:
        _, outcome, task_id = data.split(":")
        task_id = int(task_id)
        try:
            task = cues.reply(task_id, outcome)
        except (KeyError, ValueError):
            await query.edit_message_text("I could not find that task.")
            return
        if outcome == "snooze":
            plan_cue_job(cues.pending()[1])
            await query.edit_message_text(f"Snoozed: {task.title}. I will nudge you again in 15 min.")
        elif outcome == "done":
            await query.edit_message_text(f"Done: {task.title}")
        else:
            await query.edit_message_text(f"OK. {task.title} goes back to the list. No problem.")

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
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^(pick:\d+|skip|when:\d+:\d+|cue:(done|snooze|not_today):\d+)$"))
    app.job_queue.run_daily(morning, time=cfg.morning_time, name="morning_brief")
    # After a restart, put back a cue that is not sent yet. A late one runs at once and send_cue decides.
    pending = cues.pending()
    if pending is not None:
        plan_cue_job(max(pending[1], datetime.now(timezone.utc)))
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
