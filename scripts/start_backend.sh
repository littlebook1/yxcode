#!/bin/bash
# 守护进程：Backend 崩溃后自动重启
# 用法：bash scripts/start_backend.sh [--daemon]

CONDA_ENV="ccmin"
HOST="127.0.0.1"
PORT="8000"
LOG_FILE="/tmp/ccmin_backend.log"
PID_FILE="/tmp/ccmin_backend.pid"

start_server() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] 启动 Backend..." | tee -a "$LOG_FILE"
    conda run -n "$CONDA_ENV" uvicorn backend.api.server:app \
        --host "$HOST" --port "$PORT" \
        >> "$LOG_FILE" 2>&1
}

# 后台守护模式
if [ "$1" = "--daemon" ]; then
    nohup bash "$0" >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    echo "Backend 守护进程已启动，PID=$(cat $PID_FILE)，日志：$LOG_FILE"
    exit 0
fi

# 主循环：崩溃后自动重启
while true; do
    start_server
    EXIT_CODE=$?
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Backend 退出（code=$EXIT_CODE），3秒后重启..." | tee -a "$LOG_FILE"
    sleep 3
done
