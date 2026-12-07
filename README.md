# ytdlbot

[![docker image](https://github.com/tgbot-collection/ytdlbot/actions/workflows/builder.yaml/badge.svg)](https://github.com/tgbot-collection/ytdlbot/actions/workflows/builder.yaml)

**YouTube Download Bot🚀🎬⬇️**

This Telegram bot allows you to download videos from YouTube and [other supported websites](#supported-websites).

# Usage

* EU🇪🇺: [https://t.me/benny_2ytdlbot](https://t.me/benny_2ytdlbot)
* Singapore🇸🇬:[https://t.me/benny_ytdlbot](https://t.me/benny_ytdlbot)

* Join Telegram Channel https://t.me/ytdlbot0 for updates.

Just send a link directly to the bot.

# Supported websites

* YouTube
* Any websites [supported by yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)

  ### Specific link downloader (Use /spdl for these links)
    * Instagram (Videos, Photos, Reels, IGTV & carousel)
    * Pixeldrain
    * KrakenFiles

# Features

1. fast download and upload.
2. No ads
3. download & upload progress bar
4. download quality selection
5. upload format: file, video, audio
6. cache mechanism - download once for the same video.
7. Supports multiple download engines (yt-dlp, aria2, requests).

> ## Limitations
> Due to limitations on servers and bandwidth, there are some restrictions on this free service.
> * Each user is limited to 1 free downloads every day.

# Screenshots

## Normal download

![](assets/1.jpeg)

## Instagram download

![](assets/instagram.png)

![](assets/2.jpeg)

# How to deploy?

This bot can be deployed on any platform that supports Python.

## Run natively on your machine

> Project use PDM to manage dependencies.

1. <details>
    <summary>Install PDM</summary>

    You can install using pip: `pip install --user pdm`
    or for detailed instructions: [Official Docs](https://pdm-project.org/en/latest/#installation)
  
   </details>

2. Install modules using PDM: `pdm install`, or the old way use `pip install -r requirements.txt`

3. <details>
    <summary>Setting up config file</summary>

    ```
    cp .env.example .env
    ```
    
    Fill the fields in `.env`. For more information, see the comments in the `.env.example` file.

    **- Required Fields**
    - `WORKERS`: Number of workers (default is 100)
    - `APP_ID`: Telegram app ID
    - `APP_HASH`: Telegram app hash
    - `BOT_TOKEN`: Your telegram bot token
    - `OWNER`: Owner ID (separate by `,`)
    - `AUTHORIZED_USER`: List of authorized users ids, (separate by `,`)
    - `DB_DSN`: SQLite database URL (default: sqlite:///ytdlbot.sqlite)
    - `REDIS_HOST`: Redis host

    **- Optional Fields**
    - `ENABLE_FFMPEG`: Enable FFMPEG for video processing (True/False)
    - `AUDIO_FORMAT`: Desired audio format (e.g.:- mp3, wav)
    - `RATE_LIMIT`: Rate limit for requests
    - `TG_NORMAL_MAX_SIZE`: Maximum size for Telegram uploads in MB
    - `CAPTION_URL_LENGTH_LIMIT`: Maximum URL length in captions
  </details>

4. Activate virtual environment that created by PDM: `source .venv/bin/activate`

5. Finally run the bot: `python src/main.py`

## Docker

One line command to run the bot

```shell
docker run --env-file .env bennythink/ytdlbot
```

# Command

```
start - Let's start
about - What's this bot?
help - Help
spdl - Use to download specific link downloader links
direct - Download using aria2/requests engines
ytdl - Download video in group
settings - Set your preference
unsub - Unsubscribe from YouTube Channel
ping - Ping the Bot
stats - Server and bot stats
```

# Test data

<details><summary>Tap to expand</summary>

## Test video

https://www.youtube.com/watch?v=V3RtA-1b_2E

## Test Playlist

https://www.youtube.com/playlist?list=PL1Hdq7xjQCJxQnGc05gS4wzHWccvEJy0w

## Test twitter

https://twitter.com/nitori_sayaka/status/1526199729864200192
https://twitter.com/BennyThinks/status/1475836588542341124

## Test instagram

* single image: https://www.instagram.com/p/CXpxSyOrWCA/
* single video: https://www.instagram.com/p/Cah_7gnDVUW/
* reels: https://www.instagram.com/p/C0ozGsjtY0W/
* image carousel: https://www.instagram.com/p/C0ozPQ5o536/
* video and image carousel: https://www.instagram.com/p/C0ozhsVo-m8/

## Test Pixeldrain

https://pixeldrain.com/u/765ijw9i

## Test KrakenFiles

https://krakenfiles.com/view/oqmSTF0T5t/file.html

</details>

# Donation

Found this bot useful? You can donate to support the development of this bot.

## Donation Platforms

* [Buy me a coffee](https://www.buymeacoffee.com/bennythink)
* [GitHub Sponsor](https://github.com/sponsors/BennyThink)

## Stripe

You can choose to donate via Stripe.

| USD(Card, Apple Pay and Google Pay)              | CNY(Card, Apple Pay, Google Pay and Alipay)      |
|--------------------------------------------------|--------------------------------------------------|
| [USD](https://buy.stripe.com/cN203sdZB98RevC3cd) | [CNY](https://buy.stripe.com/dR67vU4p13Ox73a6oq) |
| ![](assets/USD.png)                              | ![](assets/CNY.png)                              |

## Cryptocurrency

TRX or USDT(TRC20)

![](assets/tron.png)

```
TF9peZjC2FYjU4xNMPg3uP4caYLJxtXeJS
```

# License

Apache License 2.0

### Distributed roles

Copy `.env.example` to `.env`, set Telegram credentials and matching Redis
passwords, then run `docker compose up --build -d`. Scale downloads with
`docker compose up -d --scale worker=2`. Both roles use the same image and `role.py`;
Bot publishes JSON, Worker downloads and uploads directly. Redis failure is
reported to the user. Bot settings persist in SQLite at `./data/ytdlbot.sqlite`.
Worker receives quality/format in each task; it does not need access to Bot's
SQLite file. Existing MySQL data is left untouched; it is not automatically migrated.

On a remote host, use `docker compose -f compose.worker.yml up -d` with its own
`.env`. Set `CELERY_BROKER_URL` and `CACHE_REDIS_URL` to the shared authenticated
Redis over VPN/private protected network or TLS (`rediss://`). Do not publish
Redis to the Internet. Do not share SQLite files over network filesystems.

Each Worker uses Celery solo with one in-memory Kurigram session and one event
loop. No session files are shared. Peer lookup happens before download; group
access requires the bot to remain a member. Stop sends Celery a warm shutdown;
the client and loop close after work finishes. Configure the stop grace period
for your largest uploads. In-memory sessions log in again on restart.

Tasks use late acknowledgement and uploads have no automatic retry. A crash or
Telegram upload timeout can leave delivery uncertain; check shared task status
and the chat before resubmitting. Phase 1 task 04 isolation and resource limits
remain unaccepted; these files do not establish download egress isolation.

Image CI builds both `linux/amd64` and `linux/arm64`. A push to `master`
publishes Docker Hub and GHCR tags `latest` and the full commit SHA; pull requests and manual
runs build without publishing. Version tags do not trigger image publication.

Compose health checks use a local role marker, the role's Telegram connection
flag, and bounded Redis pings. Worker checks require its own queue heartbeat and
initial Celery ready signal. These checks do not prove that the broker is
actively delivering messages or that Telegram can complete an upload. A busy
solo worker is not pinged through Celery, so health checks do not interrupt it.

The optional Flower profile requires `FLOWER_BASIC_AUTH=user:password` in `.env`:
`docker compose --profile monitoring up -d flower`. It listens only on
`127.0.0.1:5555` and is read-only. Restart all workers on the updated image
before enabling it; older workers and messages can expose task arguments.
Task events hide argument representations and failure messages. Celery remote
control is disabled to prevent Flower's worker inspection endpoints exposing
raw task payloads, so queue/active-task inspection is unavailable. Flower does
not replace the Redis task-state record and must run on a trusted host.
