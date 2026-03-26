# Durable Functions × Human-in-the-Loop エージェントシステム

Azure Durable Functions 上に構築したマルチエージェントシステムです。  
ユーザーが CLI から会話形式でエージェントと対話でき、必要に応じて複数の専門エージェント（天気）にハンドオフします。

## アーキテクチャ

```
ユーザー
  │
  │  標準入出力
  ▼
client/chat.py  ──POST /operator/operator_orchestration──▶  [Docker]
  │                                                         Durable Functions :7074
  │  ファイルポーリング                                           │ send_message activity
  │  (tmpdir/durable_messages/{user_id}.json)                │
  ▼                                                          │ POST /messages
client/message_server.py ◀─────────────────────────────────┘
  (ホスト :8765)

[Docker Compose]
  ├── durable          :7074  Azure Durable Functions (Python)
  ├── azurite          :10000-10002  ローカルストレージエミュレーター
  ├── aspire           :18888  OpenTelemetry ダッシュボード
  └── weather-mcp-server   :3002  天気予報 (Open-Meteo, 認証不要)
```

## ディレクトリ構成

```
.
├── client/
│   ├── chat.py              # 会話CLI (ユーザーが実行)
│   └── message_server.py    # ホスト側メッセージ受信サーバー (port 8765)
├── activities/
│   └── operator_activities.py  # send_message アクティビティ
├── agents/                  # 各エージェント定義
├── applications/
│   ├── apps/                # Azure Functions トリガー定義
│   └── orchestrators/       # オーケストレーター実装
├── entities/                # Durable エンティティ
├── mcp/                     # FastMCP サーバー群
│   └── weather_server.py    # 天気予報 (port 3002)
├── schemas/                 # Pydantic モデル
├── tools/                   # MCP クライアントツール
├── docker-compose.yml
├── function_app.py
├── host.json
├── local.settings.json      # ローカル開発用環境変数 (要編集)
└── requirements.txt
```

## セットアップ

### 1. 必要なツール

- Python 3.12+
- Docker / Docker Compose
- Azure Functions Core Tools v4 (ローカル実行時のみ)

### 2. 環境変数の設定

**`local.settings.json`** を編集して Azure OpenAI の設定を入力します。

```json
{
  "Values": {
    "LLM_ENDPOINT": "https://<your-resource>.openai.azure.com/openai/deployments/<deployment>",
    "LLM_API_KEY": "<YOUR_API_KEY>",
    "LLM_MODEL_ID": "<your-deployment-name>",
    "WEATHER_MCP_BASE_URL": "http://weather-mcp-server:3002",
    "MESSAGE_SERVER_URL": "http://host.docker.internal:8765"
  }
}
```

### 3. Python 依存パッケージのインストール (CLI用)

```bash
pip install httpx
```

## 起動方法

### Docker Compose で全サービスを起動

```bash
docker compose up -d --build
```

各サービスの起動確認:

```bash
docker compose ps
docker compose logs -f durable
```

### MCPサーバーのみ起動する場合

```bash
# 天気予報
docker compose up -d --build weather-mcp-server
```

## 会話CLIの使い方

Docker Compose 起動後、別ターミナルで以下を実行します。

```bash
cd client
python chat.py
```

### オプション

| オプション | デフォルト | 説明 |
|---|---|---|
| `--user-id` | 自動生成UUID | セッションを固定したいときに指定 |
| `--base-url` | `http://localhost:7074` | Azure Functions のエンドポイント |
| `--timeout` | `120` | エージェント返答の待機上限(秒) |
| `--poll-interval` | `1.0` | ファイルポーリング間隔(秒) |

### 使用例

```bash
# 基本実行
python chat.py

# user_id を固定
python chat.py --user-id user_001

# タイムアウトを延長
python chat.py --timeout 180
```

## エージェント構成

| エージェント | 役割 |
|---|---|
| OperatorAgent | ユーザー対話の受付・他エージェントへのハンドオフ判断 |
| WeatherAgent | 天気予報の取得・提供 (Open-Meteo を使用) |

## MCP サーバー

### 天気予報 — port 3002

認証不要・無料 (Open-Meteo + Nominatim)。

| ツール | 説明 |
|---|---|
| `get_weather` | 現在の天気情報 |
| `get_daily_forecast` | 最大16日間の天気予報 |
| `get_hourly_forecast` | 最大72時間の時間別予報 |

## トラブルシューティング

### `send_message` が失敗する / 返答が届かない

コンテナから `host.docker.internal:8765` に到達できているか確認:

```bash
# コンテナ内から接続テスト
docker compose exec durable curl -s http://host.docker.internal:8765/messages \
  -X POST -H "Content-Type: application/json" \
  -d '{"user_id":"test","message":"hello"}'
```

`local.settings.json` の `MESSAGE_SERVER_URL` が `http://host.docker.internal:8765` になっているか確認してください。

### Durable Functions が起動しない

```bash
docker compose logs durable
```

Azurite が先に起動しているか確認:

```bash
docker compose up -d azurite
docker compose up -d durable
```

### OpenTelemetry ダッシュボード

Aspire Dashboard で分散トレースを確認できます。

```
http://localhost:18888
```

## ポート一覧

| ポート | サービス |
|---|---|
| 7074 | Azure Durable Functions |
| 8765 | ホスト側メッセージ受信サーバー (chat.py が自動起動) |
| 10000 | Azurite Blob Storage |
| 10001 | Azurite Queue Storage |
| 10002 | Azurite Table Storage |
| 18888 | Aspire Dashboard (OpenTelemetry) |
| 3002 | 天気予報 MCP サーバー |
