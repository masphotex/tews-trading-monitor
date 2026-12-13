from __future__ import annotations

import os
import requests


def send_telegram(message: str, token: str | None = None, chat_id: str | None = None) -> tuple[bool, str]:
    """Send a user-triggered Telegram notification; never runs in background."""
    token = (token or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    chat_id = (chat_id or os.getenv("TELEGRAM_CHAT_ID", "")).strip()
    if not token or not chat_id:
        return False, "Telegram belum dikonfigurasi. Isi TELEGRAM_BOT_TOKEN dan TELEGRAM_CHAT_ID di Streamlit Secrets."
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message[:4000]},
            timeout=(5, 15),
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok"):
            return False, f"Telegram menolak pesan: {payload.get('description', 'unknown error')}"
        return True, "Peringatan Telegram berhasil dikirim."
    except requests.RequestException as exc:
        return False, f"Koneksi Telegram gagal: {str(exc)[:160]}"
    except ValueError:
        return False, "Respons Telegram bukan JSON yang valid."
