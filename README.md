# ScumBot

A Discord bot that tracks SCUM's aircraft, flights, kills and officer stockpiles across Foxhole wars.

## Features

- **Aircraft depots:** manage aircraft stock per airfield, with an activity log thread for each depot
- **Flights and kills:** check aircraft out and back in, and report kills
- **Stats:** top killers, busiest pilots and aircraft production per war
- **Officer bank:** track Rare Metal and Rare Alloy across stockpiles
- **Admin:** war switching, role-based access and configurable aircraft (`config.yaml`)

## Running locally

### 1. Create the Discord bot

In the [Discord Developer Portal](https://discord.com/developers/applications):

1. Create an application and copy its bot token.
2. Invite the bot to your server with the `bot` and `applications.commands` scopes and these permissions:
   - View Channels
   - Send Messages
   - Send Messages in Threads
   - Embed Links
   - Read Message History
   - Manage Threads

### 2. Add your token

Create a `.env` file in the project root:

```env
DISCORD_TOKEN=your-bot-token
```

### 3. Start the bot

**With Python** (3.10 or newer; the Docker image uses 3.14):

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

**Or with Docker:**

```bash
docker compose up -d --build
docker compose logs -f bot
```

Database migrations run automatically on startup. Data is stored in `data/bot.db`.

**Windows:** if startup fails with a `'charmap' codec can't decode` error, run Python in UTF-8 mode: `PYTHONUTF8=1 python main.py` (Git Bash) or `$env:PYTHONUTF8=1; python main.py` (PowerShell).

If your computer sleeps or loses its connection, the bot may log a `getaddrinfo failed` warning. That is harmless, and the bot reconnects on its own.

### 4. Set up your server

Run these in Discord:

| Command | What to set |
| --- | --- |
| `/scum config` | `war` (active war number), `faction` and `admin_role` (server owner only) |
| `/scum airfield config` | `forum` (depot threads), `controls` (control panel channel) and `aviator_role` |
| `/scum bank config` | `channel` (bank board) and `officer_role` |
