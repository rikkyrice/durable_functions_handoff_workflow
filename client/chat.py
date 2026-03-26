#!/usr/bin/env python3
"""
Durable Functions エージェントと標準入出力で会話するCLIスクリプト。

send_message アクティビティがホストの tmpdir に書き込んだファイルを直接ポーリングする。

使い方:
    python chat.py
    python chat.py --user-id my_user_123
    python chat.py --base-url http://localhost:7074 --timeout 120
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile
import uuid
from datetime import datetime, timezone

import httpx

import message_server

MSG_DIR = os.path.join(tempfile.gettempdir(), "durable_messages")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Durable Functions エージェントとの対話CLI")
    parser.add_argument(
        "--user-id",
        default=None,
        help="ユーザーID (省略時は自動生成されたUUID)",
    )
    parser.add_argument(
        "--base-url",
        default="http://localhost:7074",
        help="Azure Functions のベースURL (デフォルト: http://localhost:7074)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="エージェント返答の待機上限秒数 (デフォルト: 120)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="返答ファイルポーリング間隔(秒) (デフォルト: 1.0)",
    )
    return parser.parse_args()


async def send_input(client: httpx.AsyncClient, url: str, user_id: str, text: str) -> None:
    payload = {
        "user_id": user_id,
        "input": text,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    resp = await client.post(url, json=payload)
    resp.raise_for_status()


async def wait_for_file(
    msg_file: str,
    timeout: int,
    poll_interval: float,
) -> str | None:
    """send_message アクティビティが書き込む JSON ファイルをポーリングする。"""
    iterations = max(1, int(timeout / poll_interval))
    for _ in range(iterations):
        if os.path.exists(msg_file):
            with open(msg_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            os.remove(msg_file)
            return data.get("message", "")
        await asyncio.sleep(poll_interval)
    return None


async def read_stdin(prompt: str) -> str:
    """ブロッキングの input() をスレッドプールで実行してイベントループを止めない。"""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, input, prompt)


async def main() -> None:
    args = parse_args()
    user_id = args.user_id or str(uuid.uuid4())
    orchestration_url = f"{args.base_url}/api/operator/operator_orchestration"
    msg_file = os.path.join(MSG_DIR, f"{user_id}.json")

    # ホスト側メッセージ受信サーバーをバックグラウンドで起動
    msg_port = int(os.environ.get("MESSAGE_SERVER_PORT", str(message_server.DEFAULT_PORT)))
    srv = message_server.start_server(msg_port)

    print(f"=== Durable Functions エージェント会話CLI ===")
    print(f"user_id     : {user_id}")
    print(f"endpoint    : {orchestration_url}")
    print(f"msg server  : 0.0.0.0:{msg_port}  (コンテナからは host.docker.internal:{msg_port})")
    print(f"msg file    : {msg_file}")
    print(f"終了するには Ctrl+C を押してください。\n")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            while True:
                # --- ユーザー入力 ---
                try:
                    text = await read_stdin("あなた: ")
                except (EOFError, KeyboardInterrupt):
                    print("\n会話を終了します。")
                    break

                text = text.strip()
                if not text:
                    continue

                # --- オーケストレーターへ送信 ---
                try:
                    await send_input(client, orchestration_url, user_id, text)
                except httpx.HTTPStatusError as e:
                    print(f"[エラー] リクエスト失敗: {e.response.status_code} {e.response.text}", file=sys.stderr)
                    continue
                except httpx.RequestError as e:
                    print(f"[エラー] 接続失敗: {e}", file=sys.stderr)
                    continue

                # --- エージェント返答をファイルポーリングで待機 ---
                start = datetime.now()
                print("Agent: ", end="", flush=True)
                response = await wait_for_file(
                    msg_file,
                    timeout=args.timeout,
                    poll_interval=args.poll_interval,
                )
                end = datetime.now()
                duration = (end - start).total_seconds()

                if response is not None:
                    print(f"{response} ({duration:.2f}秒)")
                else:
                    print(f"\n(タイムアウト: {args.timeout}秒以内に返答がありませんでした)", file=sys.stderr)
    finally:
        srv.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
