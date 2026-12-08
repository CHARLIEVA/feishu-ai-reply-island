#!/bin/zsh
set -euo pipefail

ROOT_DIR="${0:A:h}"
APP_DIR="$ROOT_DIR/FeishuKnowledgeOverlay.app"
LOG_DIR="$HOME/.config/feishu-knowledge-assistant"
LOG_FILE="$LOG_DIR/server.log"
PORT=18765

mkdir -p "$LOG_DIR"

if [[ ! -x "$APP_DIR/Contents/MacOS/FeishuKnowledgeOverlay" ]]; then
  "$ROOT_DIR/build_macos_app.sh"
fi

# Start local Python backend if not already listening
if ! curl -fsS "http://127.0.0.1:$PORT/api/status" >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3 || echo /opt/homebrew/bin/python3)"
  nohup "$PYTHON_BIN" "$ROOT_DIR/server.py" --port "$PORT" >"$LOG_FILE" 2>&1 </dev/null &
  for _ in {1..20}; do
    if curl -fsS "http://127.0.0.1:$PORT/api/status" >/dev/null 2>&1; then
      break
    fi
    sleep 0.25
  done
fi

open "$APP_DIR"
echo "已启动「相关知识灵动岛」（控制台：http://127.0.0.1:$PORT）"
