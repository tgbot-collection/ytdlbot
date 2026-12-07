# ytdlbot

Telegram bot for downloading media with yt-dlp and site-specific downloaders. Send a URL in a private chat, or use `/ytdl`, `/direct` or `/spdl` with a URL. `/settings` selects quality and upload format. Availability depends on the upstream site: YouTube in particular can change access requirements or block requests, so successful downloads cannot be guaranteed.

## Before deployment

This checkout is **not yet accepted for production**. Download-process egress isolation, a hard disk quota, a complete job time limit and log redaction remain unverified; the current Compose network does not isolate downloads from private services. Single-host and remote deployments, real Telegram delivery, and remote Redis durability are also not yet accepted. See [architecture](ARCHITECTURE.md) and [deployment progress](plans/phase-04-deployment.md). Do not expose Redis publicly.

## Configuration

Copy `.env.example` to `.env` and provide `APP_ID`, `APP_HASH`, `BOT_TOKEN`, and comma-separated numeric `OWNER` IDs. `AUTHORIZED_USER` optionally restricts download handlers to a comma-separated list of IDs; other commands and settings callbacks are not covered by that check. Keep `.env` and all credentials private. The current working directory's `.env` is loaded without overriding existing process environment variables; Compose also uses `.env` for interpolation. System environment values take precedence. See `.env.example` for the remaining settings.

For Compose, generate a Redis password and set `REDIS_PASSWORD` and the password in all three Redis URLs to the same value; URL-encode special characters in URLs. Defaults use Redis databases 0 for the broker and 1 for cache and task state. Set `AUDIO_FORMAT` explicitly (for example `m4a`). `WORKERS` and `ENABLE_FFMPEG` are retained configuration fields but do not currently control the worker pool or enable FFmpeg. Upload size and caption limits are constants, not environment settings.

## Single-host test environment

Install Docker and the Compose plugin. From the repository directory, after configuring `.env`:

```sh
docker compose config --quiet
docker compose up --build -d
docker compose up -d --scale worker=2
docker compose ps
```

These commands start Redis, Bot and two solo Workers; each Worker leases its own persistent Telegram session from the local `worker-sessions` volume. Credentials and network access to Telegram are required. The Bot stores settings in `./data/ytdlbot.sqlite`; Redis data is in the Compose volume. The Worker gets user settings in each task and does not use the Bot SQLite file. Health checks are limited: they do not prove that broker delivery or Telegram uploads work. To stop without deleting data, run `docker compose down` (do not add `-v`).

Worker sessions survive container restarts, recreation, and `docker compose down` followed by `up`, provided the named volume is retained. Each process holds an exclusive file lock on its slot. Automatic slots belong to the local pool rather than container hostnames; a restarted instance may reuse another available session. Do not delete the volume with `down -v` or copy live sessions between hosts.

For non-Compose runs, `WORKER_SESSION_DIR` defaults to `data/worker-sessions`. `WORKER_SESSION_ID=auto` allocates a reusable free slot. To fix an identity, set a unique ID such as `node-a`; two processes using the same ID in the same directory are rejected. Sessions require a local Linux/macOS filesystem with file locking; do not use network storage. Remote hosts retain their own local session volumes. Keep session files private, like credentials.

Old in-memory sessions cannot be recovered after process exit. New slots require a first login: wait for any outstanding Telegram FloodWait before deploying, start only the required instances, and reuse them for later tests. Persistence reduces repeated authorization but does not bypass Telegram limits. This change leaves the Bot's existing `main` session in place.

The optional, authenticated and read-only Flower UI runs only on localhost. Set `FLOWER_BASIC_AUTH` to a unique `user:password`, restart all Workers on the current image, then run `docker compose --profile monitoring up -d flower`. Remote control is disabled; queue and active-task inspection are unavailable. Use only on a trusted host.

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

Task state is shared in Redis. Query it with `docker compose exec worker python -m task_state TASK_ID`. A stale running/uploading task may be displayed as uncertain; this does not modify it. Check the Worker and destination chat before any manual retry. The watchdog stops the Worker process but may leave downloader subprocesses alive.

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
