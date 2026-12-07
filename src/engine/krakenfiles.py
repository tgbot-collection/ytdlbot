#!/usr/bin/env python3
# coding: utf-8

# ytdlbot - krakenfiles.py

__author__ = "SanujaNS <sanujas@sanuja.biz>"

import requests
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from engine.direct import DirectDownload
from engine.security import validate_url


def krakenfiles_download(client, bot_message, url: str):
    session = requests.Session()

    def _extract_form_data(url: str) -> list[tuple[str, str]]:
        try:
            validate_url(url)
            resp = session.get(url, timeout=(10, 30), allow_redirects=False)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.content, "html.parser")

            form = soup.select_one("form#dl-form")
            token = soup.select_one("input#dl-token")
            if not form or not form.get("action") or not token or not token.get("value"):
                raise ValueError("Unable to find download form or token")
            return [(urljoin(url, form["action"]), {"token": token["value"]})]

        except requests.RequestException as e:
            raise ValueError(f"Failed to fetch page: {str(e)}")
        except Exception as e:
            raise ValueError(f"Failed to parse page: {str(e)}")

    def _get_download_url(form_data: list[tuple[str, str]]) -> str:
        for post_url, data in form_data:
            try:
                validate_url(post_url)
                response = session.post(post_url, data=data, timeout=(10, 30), allow_redirects=False)
                response.raise_for_status()

                json_data = response.json()
                if "url" in json_data:
                    return json_data["url"]

            except requests.RequestException as e:
                bot_message.edit_text(f"Error during form submission: {str(e)}")
            except ValueError as e:
                bot_message.edit_text(f"Error parsing response: {str(e)}")

        raise ValueError("Could not obtain download URL")

    def _download(url: str):
        try:
            bot_message.edit_text("Processing krakenfiles download link...")
            form_data = _extract_form_data(url)
            download_url = _get_download_url(form_data)

            bot_message.edit_text("Starting download...")
            downloader = DirectDownload(client, bot_message, download_url)
            downloader.start()

        except ValueError as e:
            bot_message.edit_text(f"Download failed!❌\n{str(e)}")
            raise
        except Exception as e:
            bot_message.edit_text(
                f"Download failed!❌\nAn error occurred: {str(e)}\nPlease check your URL and try again."
            )
            raise

    _download(url)
