import logging

import requests

log = logging.getLogger("notify")


class Notifier:
    def __init__(self, token, chat):
        self.token = token
        self.chat = chat

    def send(self, text: str) -> None:
        log.info(text)
        if not (self.token and self.chat):
            return
        try:
            requests.post(
                f"https://api.telegram.org/bot{self.token}/sendMessage",
                json={"chat_id": self.chat, "text": text[:4000]},
                timeout=10,
            )
        except requests.RequestException as exc:
            log.warning("telegram failed: %s", exc)