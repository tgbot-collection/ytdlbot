# ytdlbot

Demo bot please see [https://t.me/benny_ytdlbot](https://t.me/benny_ytdlbot).

A Telegram media downloader built with Kurigram, yt-dlp, FFmpeg, Celery and Redis. The Bot accepts requests and stores settings; Workers download media and upload directly to Telegram using their own sessions. A separate Worker is required even on a single host.

## Using the bot

| Action | How |
| --- | --- |
| Download media | Send a URL in a private chat; use `/ytdl URL` in a group |
| Download a direct file URL | `/direct URL` |
| Use a site-specific downloader | `/spdl URL` (Pixeldrain, Krakenfiles and Instagram) |
| Choose quality and upload format | `/settings` (high/medium/low; video/audio/document) |
| View personal delivery statistics | `/usage` |
| Help and service information | `/start`, `/help`, `/about`, `/ping`, `/stats` |

Audio mode extracts audio with FFmpeg; the source must contain audio. Playlists, channels and live streams are unsupported. Site availability depends on upstream access rules; YouTube success is not guaranteed.

The Bot updates its default Telegram command menu after login on each startup. No manual BotFather command-menu setup is required. Existing chat-specific or language-specific menus take precedence. Menu-update failure does not stop the service.

### Shared cache

Users of the same Bot share cached Telegram media. The cache key includes URL, quality, upload format and `AUDIO_FORMAT`. A hit resends the cached file ID to the requesting chat; an invalid reference falls back to a new download. Changing quality or format can require a new download. Cached content has no automatic expiration, so a URL whose content changes can return older media. Use separate Redis databases for different Bots.

### Demo download limit

```dotenv
DEMO_MODE=true
DAILY_DOWNLOAD_LIMIT=3
```

Each initiating user can receive up to three successful non-cached requests per UTC day with this configuration. An album counts once. Download failures consume no quota, and cached deliveries remain available without consuming quota. Invalid cached references fall back to an ordinary download that consumes quota on success.

Successful counts reset at **00:00 UTC** (08:00 Beijing time). Redis server time determines the day. Workers use atomic Redis Lua operations to reserve capacity before a non-cached upload, commit a confirmed delivery and release a definite rejection. Outstanding reservations participate in the limit across Workers and remain reserved across midnight; successful delivery counts on the confirmation day. Admission happens before upload, so a request may download locally before it is refused.

Set `DEMO_MODE=false` to skip quota checks and quota Redis operations. The code default is false; `.env.example` enables it. Configure all Bot/Worker nodes consistently and recreate containers after changes.

An unknown upload outcome (network timeout, process crash or failure to record a successful send) retains its reservation until manually reconciled against Telegram and task state. It is not a confirmed success. Do not automatically clear reservations while a Worker may still deliver. Telegram delivery and Redis cannot form one atomic transaction. See the operational notes below.

### Personal usage

`/usage` shows successful requests, file count and delivered bytes for today, this week, this month, this year and all time, plus all-time cache hits and the first recorded delivery date. Periods use **UTC+8**, with weeks beginning on Monday; this differs from the Demo quota's UTC day.

Cached deliveries count toward usage. An album counts as one request and multiple files. Statistics start with this feature, have no historical backfill and can take a few seconds to appear. Workers put confirmed delivery events in shared Redis; the Bot collects them into SQLite every five seconds with task-ID deduplication. A crash between Telegram delivery and recording the event can still lose a usage record.

## Deployment status

This checkout has not completed production acceptance. Download-process egress isolation, a hard disk quota, a complete job time limit and log redaction remain unverified. The supplied Compose network allows downloads to reach private services; URL validation alone does not isolate downloader subprocesses. Enforce and test download egress restrictions and resource limits before accepting untrusted requests. Real Telegram delivery and multi-host deployment also remain unverified. See [ARCHITECTURE.md](ARCHITECTURE.md) and [deployment progress](plans/phase-04-deployment.md).

## Deploy on one host with Docker Compose

### 1. Get the source and credentials

Install Docker with the Compose plugin, then run:

```sh
git clone https://github.com/tgbot-collection/ytdlbot.git
cd ytdlbot
cp .env.example .env
mkdir -p data
chmod 600 .env
```

Create a Telegram bot through `@BotFather` to obtain `BOT_TOKEN`. Obtain a Telegram application `APP_ID` and `APP_HASH` from [my.telegram.org](https://my.telegram.org). Set `OWNER` to your numeric Telegram user ID (multiple IDs can be comma-separated).

Edit `.env`; keep the other example settings unless you need to change them:

```dotenv
APP_ID=YOUR_NUMERIC_APP_ID
APP_HASH=YOUR_APP_HASH
BOT_TOKEN=YOUR_BOT_TOKEN
OWNER=YOUR_NUMERIC_USER_ID
# Empty permits all users to submit downloads; restrict during initial testing.
AUTHORIZED_USER=YOUR_NUMERIC_USER_ID

# Generate a password, for example with: openssl rand -hex 32
REDIS_PASSWORD=YOUR_RANDOM_HEX_PASSWORD
CELERY_BROKER_URL=redis://:YOUR_RANDOM_HEX_PASSWORD@redis:6379/0
CACHE_REDIS_URL=redis://:YOUR_RANDOM_HEX_PASSWORD@redis:6379/1
TASK_REDIS_URL=redis://:YOUR_RANDOM_HEX_PASSWORD@redis:6379/1

WORKER_CONCURRENCY=2
WORKER_QUEUES=downloads
QUEUE_DIRECT=downloads
QUEUE_GENERIC=downloads
QUEUE_SPECIAL=downloads
WORKER_SESSION_ID=auto
AUDIO_FORMAT=m4a
DEMO_MODE=true
DAILY_DOWNLOAD_LIMIT=3
```

Replace every placeholder. Use the same Redis password in all four places. Hex avoids URL-encoding issues; other passwords must be URL-encoded in URLs. The hostname `redis` is for containers on this Compose network. It does not refer to a host Redis service.

`AUTHORIZED_USER` restricts download handlers only; other commands and settings callbacks are not covered. Keep `.env`, Telegram sessions, cookies and backups private.

### 2. Configure Redis persistence and authentication

The checked-in `docker-compose.yml` starts Redis without authentication or explicit AOF/no-eviction settings. Setting `REDIS_PASSWORD` alone does not configure that server. Create `compose.override.yml` beside it:

```yaml
services:
  redis:
    command:
      - redis-server
      - --requirepass
      - ${REDIS_PASSWORD:?Set REDIS_PASSWORD in .env}
      - --appendonly
      - "yes"
      - --appendfsync
      - always
      - --maxmemory-policy
      - noeviction
```

Compose loads this override automatically for the commands below. Keep it with your deployment configuration. Redis task claims, pending usage events and quota reservations depend on durable storage and no eviction. No Redis port is published by the supplied Compose file; do not expose it to the public internet.

### 3. Build and start

```sh
docker compose config --quiet
docker compose up --build -d redis ytdl worker
docker compose ps
docker compose logs --tail=100 ytdl worker
```

Explicit service names start Redis, one Bot and one Worker. Build from the current checkout to include its changes. The Docker image includes FFmpeg, ffprobe and Deno. Initial Telegram authorization requires valid credentials and connectivity; respect any FloodWait instead of repeatedly recreating sessions.

After the first Worker is working, scale on the same host if needed:

```sh
docker compose up -d --scale worker=2 redis ytdl worker
```

Keep one Bot instance. Each Worker allocates a separate persistent session slot from the local `worker-sessions` volume. `WORKER_CONCURRENCY=2` means two task threads per Worker; two such Workers provide four task slots. The code default is currently **10**, while `.env.example` sets **20**, so set an explicit value appropriate to your host. All threads in a Worker share one Kurigram client; Telegram transfer limits apply independently.

### 4. Verify the deployment

1. Open your bot in Telegram and send `/start` and `/ping`.
2. Choose quality/format with `/settings`.
3. Submit a small public media URL you own or are authorized to test, using `/direct URL` for a direct file. Loopback/private download URLs are rejected. Confirm actual delivery in Telegram.
4. Repeat the same URL/settings to check cache delivery, then inspect `/usage` after a few seconds.
5. With Demo mode enabled, check the limit using distinct uncached requests; cached repeats do not consume quota.

Health checks cover local process readiness and Redis access. They do not prove that broker consumption or Telegram uploads work. A “No worker available” response means there is no matching queue heartbeat; check Worker startup, queue names and shared task Redis connectivity.

### 5. Stop or change configuration

```sh
# Recreate Bot and Workers after editing .env; restart alone retains old container environment.
docker compose up -d --force-recreate ytdl worker

# Stop the stack while retaining named volumes.
docker compose down
```

Allow active downloads to finish before recreating Workers. Do not add `-v` to `down` if you need the stored data. If you changed Redis server settings, recreate Redis too during a planned maintenance window.

### Stored data and sessions

| Data | Compose location | Notes |
| --- | --- | --- |
| Settings and personal usage | `./data/ytdlbot.sqlite` | Bot runs Alembic migrations at startup; Workers do not open this file |
| Broker, cache, task state and quota | `redis-data` named volume | Use the Redis override above and back up consistently |
| Worker Telegram sessions | `worker-sessions` named volume | Survives recreation while the volume is retained |
| Bot Telegram session | `/app/bot.session` in the Bot container | Current Compose does not persist this path; recreation can require authorization again |

Worker slots use file locks and require a local Linux/macOS filesystem. Do not use network filesystems or copy live sessions between hosts. `WORKER_SESSION_ID=auto` leases any available local slot; explicit IDs must be unique within that session directory. Old in-memory sessions cannot be recovered after process exit. The old `main.session` is not automatically migrated to `bot.session`.

### Flower monitoring

Flower is read-only and binds host port 5555 to loopback. It is currently a normal Compose service, **not gated by a profile**; `docker compose up -d` without service names starts it too. To start it deliberately:

```dotenv
FLOWER_BASIC_AUTH=YOUR_USER:YOUR_PASSWORD
```

```sh
docker compose up --build -d flower
```

Open [http://127.0.0.1:5555](http://127.0.0.1:5555). Without `FLOWER_BASIC_AUTH`, local access is unauthenticated. Remote control and inspection are disabled, so queue and active-task inspection are unavailable. Use on a trusted host.

## Deploy Workers on remote hosts

First provide an authenticated Redis endpoint reachable through a protected VPN/private network or TLS (`rediss://`). The single-host Compose Redis has no published port; it cannot be reached remotely as supplied. The remote Redis must provide durable persistence and no eviction. Protect all broker/cache/task-state connections.

On each remote Linux/macOS host:

1. Check out the same application revision and copy `.env.example` to a private `.env`.
2. Supply the same Telegram credentials, `OWNER`, Redis endpoints, Demo settings and `AUDIO_FORMAT` as the Bot host. Use the same broker database, cache database and task-state database across nodes.
3. Set `WORKER_QUEUES` to match the Bot's producer routes. Keep `WORKER_SESSION_ID=auto` for automatic local slots.
4. Build the current image locally, then start the Worker-only Compose file:

```sh
docker build -t bennythink/ytdlbot .
docker compose -f compose.worker.yml config --quiet
docker compose -f compose.worker.yml up -d worker
docker compose -f compose.worker.yml logs --tail=100 worker
```

The remote file has no `build` section, so build or transfer the exact matching image first. Each host retains its own local `worker-sessions` volume. Do not share the Bot's SQLite database or copy a live Telegram session across hosts. If you run the Bot host's Redis service, point it and all Workers to the endpoint you deliberately provisioned; a remote Worker does not start Redis for you.

## Run locally without Docker

Install Python 3.12, uv, FFmpeg (including ffprobe), and Redis. Run from the repository root so `.env` and relative paths are consistent. Start a local Redis server with authentication, AOF persistence and no eviction. The supplied Compose Redis is not reachable from the host at `127.0.0.1:6379` because it has no published port.

Copy `.env.example` to `.env`, fill the Telegram credentials and configure URLs for your actual local Redis:

```dotenv
CELERY_BROKER_URL=redis://:YOUR_URL_ENCODED_PASSWORD@127.0.0.1:6379/0
CACHE_REDIS_URL=redis://:YOUR_URL_ENCODED_PASSWORD@127.0.0.1:6379/1
TASK_REDIS_URL=redis://:YOUR_URL_ENCODED_PASSWORD@127.0.0.1:6379/1
DB_DSN=sqlite:///ytdlbot.sqlite
WORKER_SESSION_DIR=data/worker-sessions
WORKER_SESSION_ID=auto
WORKER_CONCURRENCY=2
```

Install dependencies, then start the Bot and Worker in separate terminals:

```sh
uv sync --locked
make bot
```

```sh
make worker
```

These targets run `uv run --locked python src/main.py --mode bot|worker`. With the virtual environment activated, you can run those Python commands directly. `make flower` starts Flower locally at `127.0.0.1:5555`.

The entry point is `src/main.py`; `--mode` overrides `MODE`, which falls back to legacy `ROLE`, then `bot`. There is no in-process download mode and no session-name CLI option. Local Bot sessions are stored beside the script (`src/bot.session`); Workers use their configured session directory. Keep each process running and stop with Ctrl+C.

## Configuration reference

The application loads the repository working directory's `.env` without overriding existing process environment variables. Compose loads `.env` into containers; explicit Compose `environment` entries override those values. In particular, Compose sets role-specific `MODE`, the Bot's `DB_DSN`, and the Worker's `WORKER_SESSION_DIR`. See [.env.example](.env.example) for the complete example.

| Variable | Meaning |
| --- | --- |
| `APP_ID`, `APP_HASH`, `BOT_TOKEN`, `OWNER` | Required by startup validation, including on Workers |
| `AUTHORIZED_USER` | Optional comma-separated user IDs allowed to submit downloads |
| `DB_DSN` | Bot SQLite URL; Compose sets `sqlite:////data/ytdlbot.sqlite` |
| `CELERY_BROKER_URL` | Shared Celery broker; normally Redis database 0 |
| `CACHE_REDIS_URL` | Shared media cache; normally Redis database 1 |
| `TASK_REDIS_URL` | Shared task state, heartbeat, pending usage and Demo quota; falls back to cache URL |
| `WORKER_CONCURRENCY` | Task threads per Worker; set explicitly |
| `WORKER_QUEUES` | Comma-separated queues consumed by a Worker |
| `QUEUE_DIRECT`, `QUEUE_GENERIC`, `QUEUE_SPECIAL` | Producer routes; default `downloads` |
| `WORKER_SESSION_DIR`, `WORKER_SESSION_ID` | Local persistent Worker session pool and slot selection |
| `TASK_MAX_SECONDS` | Whole-Worker watchdog threshold per task, 1–7199 seconds; default 3600 |
| `AUDIO_FORMAT` | Extracted audio format; default `m4a` |
| `DEMO_MODE`, `DAILY_DOWNLOAD_LIMIT` | Enable daily non-cached delivery limit and set its positive integer size |
| `FLOWER_BASIC_AUTH` | Optional single `user:password` for Flower |

`REDIS_PASSWORD` in the tutorial is consumed by the Compose override, not automatically by Python Redis clients; configure their URLs too. `REDIS_HOST` is a legacy cache fallback. `WORKERS` and `ENABLE_FFMPEG` are retained fields but do not control the Celery pool or toggle FFmpeg. Media size and caption limits are constants.

## Operations, upgrades and rollback

Task state is shared in Redis. Query a task ID shown by the Bot:

```sh
docker compose exec worker python -m task_state TASK_ID
```

Stale running/uploading work is displayed as uncertain without changing its stored state. Non-queued tasks are not automatically replayed; the application does not automatically retry downloads/uploads. Check the Worker and destination chat before a manual retry, including after uncertain queue publication. A task exceeding `TASK_MAX_SECONDS` terminates the entire Worker, interrupting its other active tasks too; downloader subprocesses may survive.

Demo reservations are stored at `ytdl:demo:quota:<user_id>` with `day`, `success`, `pending` and `task:<task_id>` fields. Unknown outcomes retain reservations rather than resetting them at midnight. Reconcile both actual delivery and Worker activity before making coordinated corrections; deleting a key can erase confirmed usage and permit extra deliveries.

For an upgrade:

1. Stop new submissions, let active tasks finish and reconcile uncertain tasks. Record the current commit/image digest.
2. Stop writers and securely back up SQLite, Redis persistence, sessions and configuration consistently. Bot startup applies Alembic migrations. Current tables include `chat_settings` and `download_usage`; legacy tables are retained, but legacy settings are not migrated.
3. Update source/images on all nodes, rebuild and recreate services, then verify with local media or an authorized test resource. Restart both Bot and Workers when deploying shared event or quota changes.
4. To roll back, stop all roles and restore matching application/data backups. Restoring old Redis data can lose claims and cause duplicate delivery; reconcile affected chats before processing resumes. Verify database compatibility before running an older image against newer SQLite data.

## Local checks

Tests use mocks and local resources. Redis integration tests require `redis-server`; media checks require FFmpeg. Passing checks does not establish real Telegram deployment acceptance.

```sh
uv sync --locked
DEMO_MODE=false PYTHONPATH=src uv run --locked python -m unittest discover -s tests
uv run --locked ruff check src tests
uv run --locked ruff format --check .
```

The Demo-specific tests enable quota behavior explicitly. The currently recorded full-suite limitation is a Worker default-concurrency assertion expecting 2 while the code defaults to 10. See [PLAN.md](PLAN.md) and [release acceptance](plans/phase-05-release.md) for current results and outstanding checks.

## License

Apache License 2.0; see [LICENSE](LICENSE).
