from datetime import datetime, timedelta

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = "8268986006:AAGePr_g2UjmXCDyW4XMKgZXs9RTzNeUBKI"


def get_tasks(context: ContextTypes.DEFAULT_TYPE):
    if "tasks" not in context.user_data:
        context.user_data["tasks"] = []
    return context.user_data["tasks"]


def get_current_task_index(context: ContextTypes.DEFAULT_TYPE):
    return context.user_data.get("current_task_index")


def set_current_task_index(context: ContextTypes.DEFAULT_TYPE, index: int | None):
    context.user_data["current_task_index"] = index


def find_next_incomplete_task_index(tasks):
    for i, task in enumerate(tasks):
        if not task.get("done", False):
            return i
    return None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Yo, I'm your accountability bot.\n"
        "Commands:\n"
        "/add <task> - add a task\n"
        "/list - show your active tasks\n"
        "/done <number> - mark a task done by number\n"
        "/focus - start check-ins on your tasks\n"
        "/stopfocus - stop check-ins\n"
        "/meeting HH:MM <title> - meeting today with reminders"
    )


async def add_task(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tasks = get_tasks(context)
    task_text = " ".join(context.args).strip()

    if not task_text:
        await update.message.reply_text(
            "Bro, you need to tell me what to add.\nExample: /add finish my CV"
        )
        return

    tasks.append({"text": task_text, "done": False})

    if get_current_task_index(context) is None:
        idx = find_next_incomplete_task_index(tasks)
        set_current_task_index(context, idx)

    await update.message.reply_text(f"Added task #{len(tasks)}: {task_text}")


async def list_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tasks = get_tasks(context)
    current_idx = get_current_task_index(context)

    pending = [(i, t) for i, t in enumerate(tasks, start=1) if not t.get("done", False)]

    if not pending:
        await update.message.reply_text(
            "You have no active tasks.\nAdd one with /add and I'll keep you accountable."
        )
        return

    lines = []
    for num, task in pending:
        zero_based_index = num - 1
        marker = "👉" if current_idx == zero_based_index else " "
        lines.append(f"{marker} {num}. ⏳ {task['text']}")

    message = "Your active tasks:\n" + "\n".join(lines)
    await update.message.reply_text(message)


async def done_task(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tasks = get_tasks(context)

    if not tasks:
        await update.message.reply_text("No tasks to complete. Add one with /add.")
        return

    if not context.args:
        await update.message.reply_text(
            "Tell me which task number is done.\nExample: /done 1"
        )
        return

    num_str = context.args[0]
    if not num_str.isdigit():
        await update.message.reply_text("Task number must be a digit, e.g. /done 1.")
        return

    index = int(num_str) - 1
    if index < 0 or index >= len(tasks):
        await update.message.reply_text("That task number doesn't exist.")
        return

    tasks[index]["done"] = True

    next_idx = find_next_incomplete_task_index(tasks)
    set_current_task_index(context, next_idx)

    await update.message.reply_text(
        f"Nice. Marked task #{index + 1} as done: {tasks[index]['text']}"
    )


async def add_meeting(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await update.message.reply_text(
            "Format: /meeting HH:MM <title>\n"
            "Example: /meeting 14:00 Call with recruiter"
        )
        return

    time_part = context.args[0]
    title = " ".join(context.args[1:]).strip()

    try:
        meeting_time_today = datetime.strptime(time_part, "%H:%M")
        now = datetime.now()
        meeting_dt = datetime(
            year=now.year,
            month=now.month,
            day=now.day,
            hour=meeting_time_today.hour,
            minute=meeting_time_today.minute,
        )
    except ValueError:
        await update.message.reply_text(
            "Time must be HH:MM in 24h.\nExample: /meeting 14:00 Call with recruiter"
        )
        return

    if meeting_dt <= datetime.now():
        await update.message.reply_text(
            "That time is in the past. Set a future time for the meeting."
        )
        return

    chat_id = update.effective_chat.id

    async def make_reminder(ctx: ContextTypes.DEFAULT_TYPE, label: str):
        await ctx.bot.send_message(
            chat_id=chat_id,
            text=f"📅 {label} for: {title}\nTime: {meeting_dt.strftime('%H:%M')}",
        )

    def schedule_reminder(offset_minutes: int, label: str):
        reminder_time = meeting_dt - timedelta(minutes=offset_minutes)
        if reminder_time > datetime.now():
            when = (reminder_time - datetime.now()).total_seconds()

            async def cb(ctx: ContextTypes.DEFAULT_TYPE):
                await make_reminder(ctx, label)

            context.job_queue.run_once(cb, when=when)

    schedule_reminder(10, "Meeting in 10 minutes")
    schedule_reminder(5, "Meeting in 5 minutes")

    async def start_cb(ctx: ContextTypes.DEFAULT_TYPE):
        await ctx.bot.send_message(
            chat_id=chat_id,
            text=f"🚨 Meeting time NOW: {title} ({meeting_dt.strftime('%H:%M')})",
        )

    when_start = (meeting_dt - datetime.now()).total_seconds()
    context.job_queue.run_once(start_cb, when=when_start)

    await update.message.reply_text(
        f"Meeting saved for {meeting_dt.strftime('%H:%M')}: {title}\n"
        "I'll remind you 10 minutes before, 5 minutes before, and right on time."
    )


async def check_in_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    job = context.job
    text = (
        "⏰ Yo, time check!\n"
        "What are you working on right now?\n"
        "Reply with:\n"
        "- Done\n"
        "- Still working\n"
        "- Haven't started"
    )
    await context.bot.send_message(chat_id=job.chat_id, text=text)


async def start_focus(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    tasks = get_tasks(context)

    next_idx = find_next_incomplete_task_index(tasks)
    if next_idx is None:
        await update.message.reply_text(
            "You don't have any active tasks yet.\nAdd one with /add before starting focus mode."
        )
        return

    current_job = context.user_data.get("focus_job")
    if current_job is not None:
        current_job.schedule_removal()

    context.user_data["focus_mode"] = True
    set_current_task_index(context, next_idx)

    job = context.job_queue.run_repeating(
        check_in_job,
        interval=2700,
        first=0,
        chat_id=chat_id,
        name=str(chat_id),
    )

    context.user_data["focus_job"] = job

    current_task = tasks[next_idx]
    await update.message.reply_text(
        "Alright, focus mode ON. 🔥\n"
        f"Current task: {current_task['text']}\n"
        "I'll check in with you every 60 seconds.\n"
        "Reply with 'done', 'still working', or 'haven't started'.\n"
        "Use /stopfocus to turn this off."
    )


async def stop_focus(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    current_job = context.user_data.get("focus_job")

    if current_job is None:
        await update.message.reply_text("You don't have focus mode running right now.")
        return

    current_job.schedule_removal()
    context.user_data["focus_job"] = None
    context.user_data["focus_mode"] = False

    await update.message.reply_text(
        "Focus mode OFF. I'll stop checking in… for now. 😏"
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    raw_text = (update.message.text or "").strip()
    text = raw_text.lower()
    focus_mode = context.user_data.get("focus_mode", False)
    tasks = get_tasks(context)
    current_idx = get_current_task_index(context)

    if not focus_mode:
        await update.message.reply_text(
            "Got your message.\n"
            "Use commands like /add, /list, /done, /focus, /stopfocus, /meeting."
        )
        return

    if "done" in text or "finished" in text or "✅" in text:
        if current_idx is not None and 0 <= current_idx < len(tasks):
            tasks[current_idx]["done"] = True
            finished_text = tasks[current_idx]["text"]
            next_idx = find_next_incomplete_task_index(tasks)
            set_current_task_index(context, next_idx)

            if next_idx is not None:
                next_task = tasks[next_idx]["text"]
                await update.message.reply_text(
                    "LETS GO! ✅ That block is done:\n"
                    f"- {finished_text}\n\n"
                    f"Next up: {next_task}\n"
                    "I'm still watching you. 👀"
                )
            else:
                await update.message.reply_text(
                    "LETS GO! ✅ You cleared all active tasks.\n"
                    "Take a breath, then add new tasks with /add when you're ready."
                )
        else:
            await update.message.reply_text(
                "Nice, done.\n"
                "I couldn't find a specific current task, but we'll sync it up when you /list or /add."
            )

    elif "still" in text or "working" in text or "more time" in text or "not yet" in text:
        await update.message.reply_text(
            "Alright, still working. I'm watching you. 👀\n"
            "Use this time properly – I'll ping you again soon."
        )

    elif "haven't started" in text or "havent started" in text or "not started" in text or "didn't start" in text:
        await update.message.reply_text(
            "Bruh. You haven't even started yet. 😤\n"
            "Put the phone down, start the task, and tell me when you're actually in it."
        )

    else:
        await update.message.reply_text(
            "Got it.\n"
            "If you're updating me, try saying 'done', 'still working', or 'haven't started'."
        )


def main() -> None:
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("add", add_task))
    app.add_handler(CommandHandler("list", list_tasks))
    app.add_handler(CommandHandler("done", done_task))
    app.add_handler(CommandHandler("focus", start_focus))
    app.add_handler(CommandHandler("stopfocus", stop_focus))
    app.add_handler(CommandHandler("meeting", add_meeting))

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    app.run_polling()


if __name__ == "__main__":
    main()
