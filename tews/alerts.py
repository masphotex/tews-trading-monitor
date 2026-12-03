from __future__ import annotations
import os
import requests


def send_telegram(message: str) -> tuple[bool, str]:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False, "Telegram not configured"
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message}, timeout=10,
        )
        response.raise_for_status()
        return True, "Telegram alert sent"
    except Exception as exc:
        return False, str(exc)[:180]
