#!/usr/bin/env python3
"""
ホスト側メッセージ受信サーバー。

Durable Functions コンテナ内の send_message アクティビティから
POST /messages を受け取り、tmpファイルに書き込む。
chat.py がそのファイルをポーリングして読み取る。

単体起動:
    python message_server.py          # port 8765
    python message_server.py 9000     # port 指定
"""

import http.server
import json
import os
import sys
import tempfile
import threading

MSG_DIR = os.path.join(tempfile.gettempdir(), "durable_messages")
DEFAULT_PORT = 8765


class _MessageHandler(http.server.BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path != "/messages":
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            self.send_response(400)
            self.end_headers()
            return

        user_id = data.get("user_id", "default")
        message = data.get("message", "")
        os.makedirs(MSG_DIR, exist_ok=True)
        msg_file = os.path.join(MSG_DIR, f"{user_id}.json")
        with open(msg_file, "w", encoding="utf-8") as f:
            json.dump({"message": message}, f, ensure_ascii=False)

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, format: str, *args: object) -> None:
        # 標準エラーへの冗長ログを抑制
        pass


def start_server(port: int = DEFAULT_PORT) -> http.server.HTTPServer:
    """バックグラウンドスレッドでサーバーを起動し、サーバーインスタンスを返す。"""
    server = http.server.HTTPServer(("0.0.0.0", port), _MessageHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    print(f"[message_server] 起動: 0.0.0.0:{port}  (msg dir: {MSG_DIR})")
    srv = start_server(port)
    try:
        threading.Event().wait()  # Ctrl+C まで待機
    except KeyboardInterrupt:
        print("\n[message_server] 停止します。")
        srv.shutdown()
