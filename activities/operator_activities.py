import os

import httpx

DEFAULT_MESSAGE_SERVER_URL = "http://host.docker.internal:8765"


async def send_message(payload: dict) -> None:
    """ホスト側の message_server へ POST してメッセージを届ける。"""
    base_url = os.environ.get("MESSAGE_SERVER_URL", DEFAULT_MESSAGE_SERVER_URL)
    url = f"{base_url}/messages"
    async with httpx.AsyncClient(timeout=10.0) as client:
        await client.post(url, json=payload)

