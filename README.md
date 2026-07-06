# TelePilot

TelePilot is a Docker-ready Python service that connects to a personal Telegram
account with Telethon, drafts short Persian replies through Ollama, and sends
each draft to a private approval bot before anything is sent from the main
account.

## Behavior

- Handles private messages only.
- Ignores groups, channels, bots, and unknown users.
- Accepts messages from Telegram contacts or `WHITELIST_USER_IDS`.
- Uses `draft_only` by default.
- Stops sensitive messages as `NEED_HUMAN`.
- Stores inbound messages, drafts, decisions, and contact rules in SQLite.
- Loads a configurable system prompt from `SYSTEM_PROMPT_PATH`.
- Keeps per-contact memory by private `chat_id` after approved replies.
- Approval actions: Approve, Reject, Edit, Regenerate, Pause Contact.

## Setup

1. Copy environment settings:

   ```bash
   cp .env.example .env
   ```

2. Fill `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `APPROVAL_BOT_TOKEN`, and
   `OWNER_USER_ID`.

3. Create the editable system prompt:

   ```bash
   cp config/system_prompt.txt.example config/system_prompt.txt
   ```

4. Configure Ollama.

   If Ollama is already installed on the same server as Docker, keep:

   ```env
   OLLAMA_BASE_URL=http://host.docker.internal:11434
   ```

   If Ollama is on another server or port, set:

   ```env
   OLLAMA_BASE_URL=http://SERVER_IP_OR_HOSTNAME:PORT
   ```

   Make sure Ollama is listening on the network interface Docker can reach. For
   a host-level Ollama service this usually means setting Ollama to listen on
   `0.0.0.0:11434` or on the server LAN address, not only `127.0.0.1`.

5. Optional: run bundled Ollama instead.

   ```bash
   docker compose --profile bundled-ollama up -d ollama
   docker compose --profile bundled-ollama exec ollama ollama pull llama3.1:8b
   ```

   Then set:

   ```env
   OLLAMA_BASE_URL=http://ollama:11434
   ```

6. Login the personal Telegram session once:

   ```bash
   docker compose run --rm telepilot python -m telepilot.auth
   ```

7. Run the service:

   ```bash
   docker compose up -d --build
   ```

## Editing A Draft

Press `Edit` in the approval bot, then reply to that approval message with the
replacement text. TelePilot will store the edited draft and show the approval
buttons again.

## System Prompt And Memory

Edit `config/system_prompt.txt` to define the assistant behavior in one place.
The path is controlled by `SYSTEM_PROMPT_PATH` and defaults to
`/config/system_prompt.txt` in Docker.

Memory is stored per private Telegram `chat_id`, which is the sender user id in
one-to-one chats. TelePilot adds an exchange to memory only after you approve and
send the draft. Sensitive, rejected, ignored, and unapproved drafts are not added
to memory.

Useful settings:

```env
MEMORY_ENABLED=true
MEMORY_TURNS=8
MAX_MEMORY_CHARS=2000
```

## Local Development

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m telepilot.auth
python -m telepilot.main
```
