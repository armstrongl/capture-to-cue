# Capture-to-cue

A small loop that helps you start tasks. You capture to one inbox, pick one task from a maximum of three, get a cue to start it, and answer a "did you start?" check.

The build plan is in the [hackweek MVP build plan](https://claude.ai/artifact/9deuBN3Kta9E46pUiUmHhn).

## Status

Day 1 (capture) is done. The bot puts each text message from you into `inbox.md`. The choose, cue, and check steps come next.

## Set up

1. Create a bot with [@BotFather](https://core.telegram.org/bots/features#botfather) and copy its token.
2. Find your chat ID. One way is to send a message to [@userinfobot](https://t.me/userinfobot).
3. Copy `.env.example` to `.env` and fill in the values.
4. Install and run:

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
| `PAUSED` | Present while the system is paused |

## Commands

| Command | What it does |
| --- | --- |
| any text | Adds the text to the inbox |
| `/pause` | Stops all cues |
| `/resume` | Starts cues again |
| `/inbox` | Shows the number of items in the inbox |

The bot ignores messages from every chat except `OWNER_CHAT_ID`.

## Tests

```sh
.venv/bin/pytest -q
```
