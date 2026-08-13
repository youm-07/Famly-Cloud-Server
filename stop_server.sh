#!/bin/bash
# stop_server.sh - Stops Family Cloud Server cleanly

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PID_FILE="server.pid"

if [ ! -f "$PID_FILE" ]; then
    echo "No server.pid file found. Server may not be running."
    exit 0
fi

PID=$(cat "$PID_FILE")

if [ -z "$PID" ]; then
    echo "PID file is empty. Removing."
    rm -f "$PID_FILE"
    exit 0
fi

if kill -0 "$PID" 2>/dev/null; then
    echo "Stopping Family Cloud Server (PID $PID)..."
    kill "$PID" 2>/dev/null
    
    # Wait up to 5 seconds for graceful shutdown
    COUNT=0
    while kill -0 "$PID" 2>/dev/null && [ $COUNT -lt 5 ]; do
        sleep 1
        COUNT=$((COUNT + 1))
    done

    # Force kill if still running
    if kill -0 "$PID" 2>/dev/null; then
        echo "Server did not stop gracefully. Force killing..."
        kill -9 "$PID" 2>/dev/null
    fi
    echo "Server stopped successfully."
else
    echo "Process $PID is not running."
fi

rm -f "$PID_FILE"
exit 0
