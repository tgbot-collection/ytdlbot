# ytdlbot

Telegram bot for downloading media with yt-dlp and site-specific downloaders. Send a URL in a private chat, or use `/ytdl`, `/direct` or `/spdl` with a URL. `/settings` selects quality and upload format. Availability depends on the upstream site: YouTube in particular can change access requirements or block requests, so successful downloads cannot be guaranteed.

## Before deployment

This checkout is **not yet accepted for production**. Download-process egress isolation, a hard disk quota, a complete job time limit and log redaction remain unverified; the current Compose network does not isolate downloads from private services. Single-host and remote deployments, real Telegram delivery, and remote Redis durability are also not yet accepted. See [architecture](ARCHITECTURE.md) and [deployment progress](plans/phase-04-deployment.md). Do not expose Redis publicly.

## Configuration

Copy `.env.example` to `.env` and provide `APP_ID`, `APP_HASH`, `BOT_TOKEN`, and comma-separated numeric `OWNER` IDs. `AUTHORIZED_USER` optionally restricts download handlers to a comma-separated list of IDs; other commands and settings callbacks are not covered by that check. Keep `.env` and all credentials private. The current working directory's `.env` is loaded without overriding existing process environment variables; Compose also uses `.env` for interpolation. System environment values take precedence. See `.env.example` for the remaining settings.

For Compose, generate a Redis password and set `REDIS_PASSWORD` and the password in all three Redis URLs to the same value; URL-encode special characters in URLs. Defaults use Redis databases 0 for the broker and 1 for cache and task state. Set `AUDIO_FORMAT` explicitly (for example `m4a`). `WORKERS` and `ENABLE_FFMPEG` are retained configuration fields but do not currently control the worker pool or enable FFmpeg. Upload size and caption limits are constants, not environment settings.

## Run locally without Docker

The application always uses Celery for downloads; there is no switch to run downloads inside the Bot process. Running `python src/main.py` from the repository root starts the Bot by default, which submits tasks to Redis. Use `python src/main.py --mode worker` to run a Worker. A separate application Worker must be running to download and upload media. Without a matching Worker heartbeat, submissions receive a “No worker available” message. The single application entry point is `src/main.py`.

Install Python 3.12, uv, FFmpeg (including ffprobe), and a local Redis service. Start Redis with authentication and persistence, then configure the repository root `.env` with Telegram credentials and Redis addresses reachable from your local processes. The Compose hostname `redis` normally works only inside the Compose network; replace it with the actual local host and port. For example, using a URL-encoded password in the placeholders below:

```dotenv
REDIS_HOST=127.0.0.1
CELERY_BROKER_URL=redis://:YOUR_URL_ENCODED_PASSWORD@127.0.0.1:6379/0
CACHE_REDIS_URL=redis://:YOUR_URL_ENCODED_PASSWORD@127.0.0.1:6379/1
TASK_REDIS_URL=redis://:YOUR_URL_ENCODED_PASSWORD@127.0.0.1:6379/1
DB_DSN=sqlite:///ytdlbot.sqlite
WORKER_QUEUES=downloads
QUEUE_DIRECT=downloads
QUEUE_GENERIC=downloads
QUEUE_SPECIAL=downloads
WORKER_SESSION_DIR=data/worker-sessions
WORKER_SESSION_ID=auto
```

Replace the placeholder with the password configured on your Redis server; do not paste this example over your Telegram credentials. Keep broker, cache and task-state configuration consistent between Bot and Workers. The supplied Compose Redis has no published port, so starting that service alone does not make it reachable at `127.0.0.1:6379` from the host.

From the repository root, install dependencies:

```sh
uv sync --locked
```

In terminal 1, start the Bot:

```sh
make bot
```

In terminal 2, start a Worker:

```sh
make worker
```

To run Flower locally, run `make flower` in a third terminal and visit http://127.0.0.1:5555. Authentication is optional; set `FLOWER_BASIC_AUTH=user:password` in `.env` to enable it. Flower uses the same Redis broker as the Worker and runs in read-only mode.

The Bot and Worker entry point is `src/main.py`; Bot handlers and mode selection are defined there. Use `python src/main.py --help` for usage. With dependencies already installed, no uv prefix or PYTHONPATH assignment is necessary.

Mode selection supports both CLI and environment configuration: `--mode` overrides `MODE` (system environment, then `.env`), and the default is `bot`. `ROLE` remains a fallback only for older environment configurations. The old `--role` and `--session-name` command-line flags have been removed.

Session names are inferred from the mode: Bot uses `bot.session`; each Worker uses `worker.session` inside a separate persistent slot directory. Starting more Workers with the same command automatically allocates separate slots, so same filenames do not share a SQLite database. No session-name parameter is needed. A duplicate Bot instance is rejected by a file lock rather than opening the same session concurrently.

Each Worker uses the Celery `threads` pool with `WORKER_CONCURRENCY=2` by default. Its task threads share one Kurigram client and one persistent Telegram session. Kurigram still limits file transfers independently. Set `WORKER_CONCURRENCY=1` to run one task at a time.

Run all commands from the repository root to load the same `.env` and use consistent relative database/session paths. Keep the processes running and stop each with Ctrl+C. Reuse authorized Workers during tests and respect any active FloodWait. The Bot previously used `main.session`; switching to the new `bot` name requires an initial login unless you migrate the old file while all its users are stopped. Do not rename or copy a live session.

## Single-host test environment

Install Docker and the Compose plugin. From the repository directory, after configuring `.env`:

```sh
docker compose config --quiet
docker compose up --build -d
docker compose up -d --scale worker=2
docker compose ps
```

These commands start Redis, Bot and two Workers; each Worker leases its own persistent Telegram session from the local `worker-sessions` volume. Credentials and network access to Telegram are required. The Bot stores settings in `./data/ytdlbot.sqlite`; Redis data is in the Compose volume. The Worker gets user settings in each task and does not use the Bot SQLite file. Health checks are limited: they do not prove that broker delivery or Telegram uploads work. To stop without deleting data, run `docker compose down` (do not add `-v`).

Worker sessions survive container restarts, recreation, and `docker compose down` followed by `up`, provided the named volume is retained. Each process holds an exclusive file lock on its slot. Automatic slots belong to the local pool rather than container hostnames; a restarted instance may reuse another available session. Do not delete the volume with `down -v` or copy live sessions between hosts.

For non-Compose runs, `WORKER_SESSION_DIR` defaults to `data/worker-sessions`. `WORKER_SESSION_ID=auto` allocates a reusable free slot. To fix an identity, set a unique ID such as `node-a`; two processes using the same ID in the same directory are rejected. Sessions require a local Linux/macOS filesystem with file locking; do not use network storage. Remote hosts retain their own local session volumes. Keep session files private, like credentials.

Old in-memory sessions cannot be recovered after process exit. New slots require a first login: wait for any outstanding Telegram FloodWait before deploying, start only the required instances, and reuse them for later tests. Persistence reduces repeated authorization but does not bypass Telegram limits. The Bot now uses the mode-derived name `bot`; existing `main.session` files are not automatically moved.

The optional, read-only Flower UI runs only on localhost. Set `FLOWER_BASIC_AUTH` to a unique `user:password` if authentication is desired, restart all Workers on the current image, then run `docker compose --profile monitoring up -d flower`. With authentication unset, anyone with local access can open Flower. Remote control is disabled; queue and active-task inspection are unavailable. Use only on a trusted host.

## Remote Workers

On the Bot host use the single-host setup, and on each remote host use the same image and `compose.worker.yml` with its own `.env`:

```sh
docker compose -f compose.worker.yml config --quiet
docker compose -f compose.worker.yml up -d
```

Point `CELERY_BROKER_URL`, `CACHE_REDIS_URL`, and `TASK_REDIS_URL` on all hosts to the same authenticated Redis databases, using a protected VPN/private network or TLS (`rediss://`). Set matching producer routes and `WORKER_QUEUES`. The local Compose Redis has no published port; remote access requires a separately protected Redis endpoint. Remote Redis must provide durable persistence and no eviction equivalent to the local AOF configuration. Never share the SQLite file over a network filesystem.

## Upgrade and rollback

1. Stop submissions and allow active tasks to finish. Check the target chat and shared task state before handling incomplete work; upload results may be uncertain. Back up the existing database, Redis persistent data and configuration securely using database-consistent backups while their writers are stopped. Record the existing image digest or commit.
2. The Bot applies Alembic migrations at startup. A fresh database stores settings in one `chat_settings` table. Legacy tables are left untouched, but their settings are not migrated; the new table starts with defaults. To keep old settings, plan and verify a separate migration before upgrading.
3. Update the checkout/image and configuration, then start the test environment above and verify settings and delivery with local media or an authorized test resource. Do not use YouTube success as the acceptance criterion. Do not delete the old database or backups.
4. If rollback is needed, stop all roles, restore the matching previous image and consistent data backups, and start the prior deployment using its own configuration. Restoring Redis to an earlier point can lose task claims and cause duplicate delivery; reconcile all affected tasks and chats before processing resumes. Verify compatibility before using a newer SQLite database with an older version; restoring its matching backup is safer.

Task state is shared in Redis. Query it with `docker compose exec worker python -m task_state TASK_ID`. A stale running/uploading task may be displayed as uncertain; this does not modify it. Check the Worker and destination chat before any manual retry. If any task exceeds `TASK_MAX_SECONDS`, the watchdog stops the Worker process, interrupting all its in-flight tasks. Downloader subprocesses may survive.

## Local checks

With Python 3.12, uv, FFmpeg and Redis available:

```sh
UV_CACHE_DIR=/tmp/ytdl-uv uv sync --locked
UV_CACHE_DIR=/tmp/ytdl-uv PYTHONPATH=src uv run --locked python -m unittest discover -s tests
UV_CACHE_DIR=/tmp/ytdl-uv uv run --locked ruff check src tests
UV_CACHE_DIR=/tmp/ytdl-uv uv run --locked ruff format --check .
```

Ruff configuration is in `pyproject.toml`. Run `uv run --locked ruff format .` to format Python files. Audio mode extracts an audio-only file using FFmpeg, including for direct media URLs; the source must contain audio.

Tests use mocks or local resources; passing them does not establish a real Telegram deployment. See [Phase 5](plans/phase-05-release.md) for release acceptance and outstanding checks.

## License

Apache License 2.0; see [LICENSE](LICENSE).

### Personal usage

Use `/usage` to view your own successful requests, file count and delivered size for today,
this week, this month, this year and all time, plus all-time cache hits and the first recorded
delivery date. Weeks begin on Monday; all periods use Beijing time (UTC+8).
Cached deliveries count toward usage; an album counts as one request and multiple files.
Statistics start with this feature and may take a few seconds to update.

The Bot automatically migrates its SQLite database on startup and collects confirmed delivery
records from the shared task Redis. Restart both Bot and Workers when deploying this feature.
Keep the Bot database volume and durable task Redis backed up. Workers do not access the SQLite file.

The Bot also updates its default Telegram command menu automatically after login on every
startup, with English descriptions. No manual BotFather command setup is required. A menu update
failure is logged and does not prevent downloads; the next startup attempts the update again.
Existing chat-specific or language-specific command menus take precedence over this default menu.

## Demo download limit

Set `DEMO_MODE=true` and `DAILY_DOWNLOAD_LIMIT=3` in `.env` on all Bot/Worker nodes (restart after changes). With `DEMO_MODE=false` (the code default), quota Redis operations are skipped. The example configuration enables demo mode.

Each initiating user can receive at most three successful non-cached download requests per UTC day. An album counts once. Cached deliveries remain available at the limit and do not consume quota; invalid cached references fall back to a normal charged delivery. Download failures consume no quota. Admission occurs immediately before media upload, so a request may download locally before being refused.

Workers use one atomic Redis Lua script against shared `TASK_REDIS_URL` (fallback `CACHE_REDIS_URL`) to reserve slots, commit confirmed deliveries and release definite failures. Redis server time determines the UTC day, resetting successful counts at 00:00; outstanding uploads still reserve capacity across midnight and count on the day delivery is confirmed. Every Worker must use identical demo settings and shared durable, non-evicting Redis. Redis failures prevent new non-cached uploads.

An unknown upload outcome (network timeout, process crash, or failure to record a successful send) retains its reservation to avoid exceeding the limit. It is not counted as a confirmed success, but requires manual reconciliation against Telegram and task state. Reservations are stored in `ytdl:demo:quota:<user_id>` as `task:<task_id>` fields plus a `pending` counter; never clear them while a Worker may still deliver. Telegram delivery and Redis cannot form a single atomic transaction.
