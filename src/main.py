"""Single application entry point for Bot and Worker modes."""

import argparse
import functools
import logging
import os
import re
import threading
import time
import typing
from io import BytesIO
from typing import Any

import psutil
import pyrogram.errors
from pyrogram import Client, enums, filters, idle, types

from config import (
    APP_HASH,
    APP_ID,
    AUTHORIZED_USER,
    BOT_TOKEN,
    ENABLE_FFMPEG,
    OWNER,
    BotText,
    validate_config,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run the Telegram Bot or a Celery Worker.")
    parser.add_argument("--mode", choices=("bot", "worker"), help="Run mode (overrides MODE; default: bot)")
    args = parser.parse_args(argv)
    args.mode = args.mode if args.mode is not None else os.environ.get("MODE", os.environ.get("ROLE", "bot"))
    if args.mode not in {"bot", "worker"}:
        parser.error("MODE must be bot or worker")
    return args


startup_args = parse_args() if __name__ == "__main__" else None

from database.model import (
    get_format_settings,
    get_quality_settings,
    migrate,
    set_user_settings,
)
from engine import direct_entrance, youtube_entrance, special_download_entrance
from engine.security import validate_url
from utils import extract_url_and_name, sizeof_fmt, timeof_fmt

logging.getLogger("apscheduler.executors.default").propagate = False


def create_app(name: str, workers: int = min(32, (os.cpu_count() or 0) + 4)) -> Client:
    return Client(
        name,
        APP_ID,
        APP_HASH,
        bot_token=BOT_TOKEN,
        workers=workers,
        # max_concurrent_transmissions=max(1, WORKERS // 2),
        # https://github.com/pyrogram/pyrogram/issues/1225#issuecomment-1446595489
    )


app = None


def private_use(func):
    @functools.wraps(func)
    def wrapper(client: Client, message: types.Message):
        chat_id = getattr(message.from_user, "id", None)

        # message type check
        if message.chat.type != enums.ChatType.PRIVATE and not getattr(message, "text", "").lower().startswith(
            ("/ytdl", "/direct", "/spdl")
        ):
            logging.debug("Ignoring group message")
            return

        # authorized users check
        if AUTHORIZED_USER:
            users = [int(i) for i in AUTHORIZED_USER.split(",")]
        else:
            users = []

        if users and chat_id not in users:
            message.reply_text("You are not authorized to use this bot.")
            return

        return func(client, message)

    return wrapper


def start_handler(client: Client, message: types.Message):
    from_id = message.chat.id
    logging.info("%s welcome to youtube-dl bot!", message.from_user.id)
    client.send_chat_action(from_id, enums.ChatAction.TYPING)
    client.send_message(
        from_id,
        BotText.start,
        disable_web_page_preview=True,
    )


def help_handler(client: Client, message: types.Message):
    chat_id = message.chat.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)
    client.send_message(chat_id, BotText.help, disable_web_page_preview=True)


def about_handler(client: Client, message: types.Message):
    chat_id = message.chat.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)
    client.send_message(chat_id, BotText.about)


def ping_handler(client: Client, message: types.Message):
    chat_id = message.chat.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)

    start = time.perf_counter()
    reply = client.send_message(chat_id, "Starting Ping...")
    ping_time = (time.perf_counter() - start) * 1000
    client.edit_message_text(chat_id=reply.chat.id, message_id=reply.id, text=f"Ping: {ping_time:.2f} ms")


def stats_handler(client: Client, message: types.Message):
    chat_id = message.chat.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)
    cpu_usage = psutil.cpu_percent()
    total, used, free, disk = psutil.disk_usage("/")
    swap = psutil.swap_memory()
    memory = psutil.virtual_memory()
    boot_time = psutil.boot_time()

    owner_stats = (
        "\n\n⌬─────「 Stats 」─────⌬\n\n"
        f"<b>╭🖥️ **CPU Usage »**</b>  __{cpu_usage}%__\n"
        f"<b>├💾 **RAM Usage »**</b>  __{memory.percent}%__\n"
        f"<b>╰🗃️ **DISK Usage »**</b>  __{disk}%__\n\n"
        f"<b>╭📤Upload:</b> {sizeof_fmt(psutil.net_io_counters().bytes_sent)}\n"
        f"<b>╰📥Download:</b> {sizeof_fmt(psutil.net_io_counters().bytes_recv)}\n\n\n"
        f"<b>Memory Total:</b> {sizeof_fmt(memory.total)}\n"
        f"<b>Memory Free:</b> {sizeof_fmt(memory.available)}\n"
        f"<b>Memory Used:</b> {sizeof_fmt(memory.used)}\n"
        f"<b>SWAP Total:</b> {sizeof_fmt(swap.total)} | <b>SWAP Usage:</b> {swap.percent}%\n\n"
        f"<b>Total Disk Space:</b> {sizeof_fmt(total)}\n"
        f"<b>Used:</b> {sizeof_fmt(used)} | <b>Free:</b> {sizeof_fmt(free)}\n\n"
        f"<b>Physical Cores:</b> {psutil.cpu_count(logical=False)}\n"
        f"<b>Total Cores:</b> {psutil.cpu_count(logical=True)}\n\n"
        f"<b>🤖Bot Uptime:</b> {timeof_fmt(time.time() - botStartTime)}\n"
        f"<b>⏲️OS Uptime:</b> {timeof_fmt(time.time() - boot_time)}\n"
    )

    user_stats = (
        "\n\n⌬─────「 Stats 」─────⌬\n\n"
        f"<b>╭🖥️ **CPU Usage »**</b>  __{cpu_usage}%__\n"
        f"<b>├💾 **RAM Usage »**</b>  __{memory.percent}%__\n"
        f"<b>╰🗃️ **DISK Usage »**</b>  __{disk}%__\n\n"
        f"<b>╭📤Upload:</b> {sizeof_fmt(psutil.net_io_counters().bytes_sent)}\n"
        f"<b>╰📥Download:</b> {sizeof_fmt(psutil.net_io_counters().bytes_recv)}\n\n\n"
        f"<b>Memory Total:</b> {sizeof_fmt(memory.total)}\n"
        f"<b>Memory Free:</b> {sizeof_fmt(memory.available)}\n"
        f"<b>Memory Used:</b> {sizeof_fmt(memory.used)}\n"
        f"<b>Total Disk Space:</b> {sizeof_fmt(total)}\n"
        f"<b>Used:</b> {sizeof_fmt(used)} | <b>Free:</b> {sizeof_fmt(free)}\n\n"
        f"<b>🤖Bot Uptime:</b> {timeof_fmt(time.time() - botStartTime)}\n"
    )

    if message.from_user.id in OWNER:
        message.reply_text(owner_stats)
    else:
        message.reply_text(user_stats)


def usage_handler(client: Client, message: types.Message):
    from usage import render_usage

    if not message.from_user:
        message.reply_text("Personal usage is unavailable for anonymous senders.")
        return
    if AUTHORIZED_USER and message.from_user.id not in [int(i) for i in AUTHORIZED_USER.split(",")]:
        message.reply_text("You are not authorized to use this bot.")
        return
    try:
        text = render_usage(message.from_user.id)
    except Exception:
        logging.exception("Cannot read usage statistics")
        text = "Usage statistics are temporarily unavailable. Please try again later."
    message.reply_text(text, parse_mode=enums.ParseMode.DISABLED)


def settings_handler(client: Client, message: types.Message):
    chat_id = message.chat.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)
    markup = types.InlineKeyboardMarkup(
        [
            [  # First row
                types.InlineKeyboardButton("send as document", callback_data="document"),
                types.InlineKeyboardButton("send as video", callback_data="video"),
                types.InlineKeyboardButton("send as audio", callback_data="audio"),
            ],
            [  # second row
                types.InlineKeyboardButton("High Quality", callback_data="high"),
                types.InlineKeyboardButton("Medium Quality", callback_data="medium"),
                types.InlineKeyboardButton("Low Quality", callback_data="low"),
            ],
        ]
    )

    quality = get_quality_settings(chat_id)
    send_type = get_format_settings(chat_id)
    client.send_message(chat_id, BotText.settings.format(quality, send_type), reply_markup=markup)


@private_use
def direct_download(client: Client, message: types.Message):
    chat_id = message.chat.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)
    message_text = message.text
    url, new_name = extract_url_and_name(message_text)

    if url is None or not re.findall(r"^https?://", url.lower()):
        message.reply_text("Send me a correct LINK.")
        return
    try:
        check_link(url)
    except ValueError as exc:
        message.reply_text(str(exc))
        return
    bot_msg = message.reply_text("Direct download request received.")
    bot_msg.request_user_id = message.from_user.id if message.from_user else None
    direct_entrance(client, bot_msg, url)


@private_use
def spdl_handler(client: Client, message: types.Message):
    chat_id = message.chat.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)
    message_text = message.text
    url, new_name = extract_url_and_name(message_text)

    if url is None or not re.findall(r"^https?://", url.lower()):
        message.reply_text("Something wrong 🤔.\nCheck your URL and send me again.")
        return
    try:
        check_link(url)
    except ValueError as exc:
        message.reply_text(str(exc))
        return
    bot_msg = message.reply_text("SPDL request received.")
    bot_msg.request_user_id = message.from_user.id if message.from_user else None
    special_download_entrance(client, bot_msg, url)


@private_use
def ytdl_handler(client: Client, message: types.Message):
    # for group only
    client.send_chat_action(message.chat.id, enums.ChatAction.TYPING)
    message_text = message.text
    url, new_name = extract_url_and_name(message_text)

    if url is None or not re.findall(r"^https?://", url.lower()):
        message.reply_text("Check your URL.")
        return

    try:
        check_link(url)
    except ValueError as exc:
        message.reply_text(str(exc))
        return
    bot_msg = message.reply_text("Group download request received.")

    bot_msg.request_user_id = message.from_user.id if message.from_user else None
    youtube_entrance(client, bot_msg, url)


def check_link(url: str):
    validate_url(url)
    if re.findall(r"^https://www\.youtube\.com/channel/", url) or "list" in url:
        # TODO maybe using ytdl.extract_info
        raise ValueError("Playlist or channel download are not supported at this moment.")


@private_use
def download_handler(client: Client, message: types.Message):
    chat_id = message.from_user.id
    client.send_chat_action(chat_id, enums.ChatAction.TYPING)
    url = message.text

    try:
        check_link(url)
        # raise pyrogram.errors.exceptions.FloodWait(10)
        bot_msg: types.Message | Any = message.reply_text("Task received.")
        client.send_chat_action(chat_id, enums.ChatAction.UPLOAD_VIDEO)
        bot_msg.request_user_id = message.from_user.id if message.from_user else None
        youtube_entrance(client, bot_msg, url)
    except pyrogram.errors.Flood as e:
        f = BytesIO()
        f.write(str(e).encode())
        f.write(b"Your job will be done soon. Just wait!")
        f.name = "Please wait.txt"
        message.reply_document(f, caption=f"Flood wait! Please wait {e} seconds...")
        f.close()
        client.send_message(OWNER, f"Flood wait! 🙁 {e} seconds....")
        time.sleep(e.value)
    except ValueError as e:
        message.reply_text(e.__str__())
    except Exception as e:
        logging.error("Download failed (%s)", type(e).__name__)
        message.reply_text("❌ Download failed.")


def format_callback(client: Client, callback_query: types.CallbackQuery):
    chat_id = callback_query.message.chat.id
    data = callback_query.data
    logging.info("Setting %s file type to %s", chat_id, data)
    callback_query.answer(f"Your send type was set to {callback_query.data}")
    set_user_settings(chat_id, "format", data)


def quality_callback(client: Client, callback_query: types.CallbackQuery):
    chat_id = callback_query.message.chat.id
    data = callback_query.data
    logging.info("Setting %s download quality to %s", chat_id, data)
    callback_query.answer(f"Your default engine quality was set to {callback_query.data}")
    set_user_settings(chat_id, "quality", data)



def sync_bot_commands(client: Client):
    commands = [
        types.BotCommand("start", "Start the bot"),
        types.BotCommand("help", "Show help and download instructions"),
        types.BotCommand("settings", "Choose media format and quality"),
        types.BotCommand("usage", "View your personal download usage"),
        types.BotCommand("direct", "Download a direct file URL"),
        types.BotCommand("spdl", "Download from a supported special website"),
        types.BotCommand("ytdl", "Download a media URL in a group"),
        types.BotCommand("stats", "View system statistics"),
        types.BotCommand("ping", "Check bot response time"),
        types.BotCommand("about", "About this bot"),
    ]
    try:
        if not client.set_bot_commands(commands, scope=types.BotCommandScopeDefault(), language_code=""):
            raise RuntimeError("Telegram did not confirm the command update")
    except Exception as exc:
        # Command menus are optional. Avoid logging exception text that might contain credentials.
        logging.warning("Bot command menu update failed (%s); will retry on next startup", type(exc).__name__)
    else:
        logging.info("Bot command menu updated")


def run_bot():
    global app, botStartTime
    app = create_app("bot")
    app.on_message(filters.command(["start"]))(start_handler)
    app.on_message(filters.command(["help"]))(help_handler)
    app.on_message(filters.command(["about"]))(about_handler)
    app.on_message(filters.command(["ping"]))(ping_handler)
    app.on_message(filters.command(["stats"]))(stats_handler)
    app.on_message(filters.command(["usage"]))(usage_handler)
    app.on_message(filters.command(["settings"]))(settings_handler)
    app.on_message(filters.command(["direct"]))(direct_download)
    app.on_message(filters.command(["spdl"]))(spdl_handler)
    app.on_message(filters.command(["ytdl"]) & filters.group)(ytdl_handler)
    app.on_message(filters.incoming & filters.text)(download_handler)
    app.on_callback_query(filters.regex(r"document|video|audio"))(format_callback)
    app.on_callback_query(filters.regex(r"high|medium|low"))(quality_callback)
    migrate()
    from usage import start_collector

    usage_stop, usage_thread = start_collector()
    botStartTime = time.time()
    banner = """
▌ ▌         ▀▛▘     ▌       ▛▀▖              ▜            ▌
▝▞  ▞▀▖ ▌ ▌  ▌  ▌ ▌ ▛▀▖ ▞▀▖ ▌ ▌ ▞▀▖ ▌  ▌ ▛▀▖ ▐  ▞▀▖ ▝▀▖ ▞▀▌
 ▌  ▌ ▌ ▌ ▌  ▌  ▌ ▌ ▌ ▌ ▛▀  ▌ ▌ ▌ ▌ ▐▐▐  ▌ ▌ ▐  ▌ ▌ ▞▀▌ ▌ ▌
 ▘  ▝▀  ▝▀▘  ▘  ▝▀▘ ▀▀  ▝▀▘ ▀▀  ▝▀   ▘▘  ▘ ▘  ▘ ▝▀  ▝▀▘ ▝▀▘

By @BennyThink
    """
    print(banner)
    from health import start_monitor

    start_monitor("bot", lambda: app.is_connected)
    from worker_session import session_file_lock

    try:
        with session_file_lock(app.workdir / "bot.session.lock"):
            app.start()
            try:
                sync_bot_commands(app)
                idle()
            finally:
                app.stop()
    finally:
        usage_stop.set()
        usage_thread.join(timeout=10)


def main(argv=None):
    args = startup_args if argv is None and startup_args is not None else parse_args(argv)
    os.environ["MODE"] = args.mode
    validate_config()
    if args.mode == "bot":
        run_bot()
    else:
        from queue_tasks import celery_app
        from worker_runtime import connected, start, stop
        from routing import Heartbeat, worker_queues
        from celery.signals import worker_ready, worker_shutdown
        from health import start_monitor

        try:
            concurrency = int(os.environ.get("WORKER_CONCURRENCY", "10"))
            if concurrency < 1:
                raise ValueError
        except ValueError:
            raise SystemExit("WORKER_CONCURRENCY must be a positive integer") from None

        ready = threading.Event()
        worker_ready.connect(lambda **kwargs: ready.set(), weak=False)
        worker_shutdown.connect(lambda **kwargs: ready.clear(), weak=False)

        heartbeat = Heartbeat(worker_queues())
        try:
            start()
            heartbeat.start()
            start_monitor(
                "worker",
                lambda: ready.is_set() and heartbeat.thread.is_alive() and connected(),
                heartbeat,
            )
            celery_app.worker_main(
                [
                    "worker",
                    "--pool=threads",
                    f"--concurrency={concurrency}",
                    "--loglevel=INFO",
                    "-Q",
                    ",".join(heartbeat.queues),
                ]
            )
        finally:
            try:
                heartbeat.stop()
            finally:
                stop()


if __name__ == "__main__":
    main()
