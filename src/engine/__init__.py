"""Compatibility entry points; queue producers are loaded lazily."""


def youtube_entrance(client, bot_message, url):
    from queue_tasks import submit

    return submit(bot_message, url, "generic")


def direct_entrance(client, bot_message, url):
    from queue_tasks import submit

    return submit(bot_message, url, "direct")


def special_download_entrance(client, bot_message, url):
    from queue_tasks import submit

    return submit(bot_message, url, "special")
