# Capture-to-cue

A small loop that helps you start tasks. You capture to one inbox, pick one task from a maximum of three, get a cue to start it, and answer a "did you start?" check.

The build plan is in the [hackweek MVP build plan](https://claude.ai/artifact/9deuBN3Kta9E46pUiUmHhn).

## Status

Days 1, 2, and 3 are done.

- **Capture**: the bot puts each text message from you into `inbox.md`.
- **Choose**: each morning, and when you send `/brief`, the bot sorts the inbox into tasks and offers a maximum of 3. You tap one to pick it.

- **Cue**: after you pick a task, you choose when to start (now, in 15 min, in 1 h, or in 2 h). At that time the bot sends one nudge with the first step and three buttons: Done, Snooze 15 min, and Not today.

The check step comes next.

## How "cue" works

- The cue time is in `state.json`, so a restart does not lose it.
- If the bot was off or the Mac was asleep, a cue up to 2 hours late is still sent. A cue later than that is logged as missed and is not sent.
- While the system is paused, cues are not sent.
- "Not today" puts the task back in the list with no penalty.
- Each cue and each reply goes to `events.jsonl` with the reply time, for the measures later.

## How "choose" works

1. The LLM (Claude Haiku) reads the inbox. For each item that is a task, it writes a short title, the first physical step, and a time estimate. Items that are only ideas go to `notes.md`.
2. Plain code picks the 3 tasks for the brief: tasks in "Now" first, then the oldest open tasks. The LLM does not choose.
3. You tap a number. That task goes into "Now", which holds a maximum of 3 tasks.

If there is no API key, the API fails, or the daily token cap is reached, each inbox item becomes a task with its raw text and no first step. Capture never depends on the API.

## Set up

1. Create a bot with [@BotFather](https://core.telegram.org/bots/features#botfather) and copy its token.
2. Find your chat ID. One way is to send a message to [@userinfobot](https://t.me/userinfobot).
3. Optional: create a Claude API key in the [Claude Console](https://console.anthropic.com) and set a monthly spend limit there.
4. Copy `.env.example` to `.env` and fill in the values.
5. Install and run:

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
set -a; . ./.env; set +a
.venv/bin/cue-bot
```

## Memory files

The bot keeps all state in `DATA_DIR` (default `~/cue-data`). That folder is its own git repo, and the bot commits after each write. Keep it out of this code repo, because it holds your personal data.

| File | Contents |
| --- | --- |
| `inbox.md` | Raw captures, one bullet per item |
| `events.jsonl` | One JSON line per event, for measures later |
| `tasks.json` | All tasks with their status: open, now, done, or dropped |
| `notes.md` | Inbox items that were ideas, not tasks |
| `state.json` | The task that you picked last and its cue time |
| `usage.json` | LLM tokens used per day |
| `PAUSED` | Present while the system is paused |

## Commands

| Command | What it does |
| --- | --- |
| any text | Adds the text to the inbox |
| `/brief` | Sorts the inbox and shows up to 3 tasks to pick from |
| `/now` | Shows the "Now" list |
| `/pause` | Stops all cues and the morning brief |
| `/resume` | Starts cues again |
| `/inbox` | Shows the number of items in the inbox |

The bot ignores messages from every chat except `OWNER_CHAT_ID`.

## Tests

```sh
.venv/bin/pytest -q
```
