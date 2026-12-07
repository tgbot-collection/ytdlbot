"""Application-level URL checks; a network egress firewall is still required."""

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import requests


def validate_url(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Only public HTTP(S) URLs are allowed")
        addresses = socket.getaddrinfo(
            parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
        if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise ValueError("URL resolves to a non-public address")
    except (TypeError, socket.gaierror, UnicodeError) as exc:
        raise ValueError("Invalid or unresolvable URL") from exc
    return url


def public_get(url, **kwargs):
    for _ in range(6):
        validate_url(url)
        response = requests.get(url, allow_redirects=False, timeout=(10, 30), **kwargs)
        if response.is_redirect:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise ValueError("Invalid redirect")
            url = urljoin(url, location)
            continue
        return response
    raise ValueError("Too many redirects")
