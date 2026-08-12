#!/bin/bash
# start_server.sh - Starts Flask application for Family Cloud Server

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PID_FILE="server.pid"
LOG_DIR="logs"
APP_LOG="$LOG_DIR/app.log"

mkdir -p "$LOG_DIR"

if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
        echo "Server is already running with PID $PID."
        exit 0
    else
        echo "Stale PID file found. Removing."
        rm -f "$PID_FILE"
    fi
fi

echo "Starting Family Cloud Server..."
nohup python app.py > "$APP_LOG" 2>&1 &
NEW_PID=$!

echo "$NEW_PID" > "$PID_FILE"
echo "Server started with PID $NEW_PID."

# Wait briefly for startup
sleep 2
if kill -0 "$NEW_PID" 2>/dev/null; then
    echo "Server process $NEW_PID is active."
    exit 0
else
    echo "ERROR: Server process failed to start. Check $APP_LOG."
    rm -f "$PID_FILE"
    exit 1
fi
