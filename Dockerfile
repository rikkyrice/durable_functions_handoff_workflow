FROM quay.io/lib/python:3.12-slim

# Install prerequisites: curl, ca-certs, gnupg, ICU runtime, Node.js & npm
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates gnupg libicu72 nodejs npm \
    && rm -rf /var/lib/apt/lists/*

# Install Azure Functions Core Tools v4 via npm
RUN npm install -g azure-functions-core-tools@4 --unsafe-perm true

# プロジェクト配置と PYTHONPATH 設定（/workspace/functions 配下に置く）
ENV APP_ROOT=/workspace \
    FUNC_DIR=/workspace/functions \
    PYTHONPATH=/workspace

WORKDIR ${FUNC_DIR}

COPY requirements.txt ${FUNC_DIR}/
RUN pip install --no-cache-dir -r ${FUNC_DIR}/requirements.txt

# アプリケーションコードをコピー（カレント Docker コンテキスト＝functions ディレクトリの中身）
COPY . ${FUNC_DIR}/

# ポートを公開（コンテナ内で 7071 番を使用）
EXPOSE 7071

# コンテナ起動時に実行（Functions ホストを 7071 番ポートで起動）
CMD ["func", "start", "--verbose", "--cors", "*", "--port", "7071"]