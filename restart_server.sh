#!/bin/bash
# restart_server.sh - Restarts Family Cloud Server

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "Restarting Family Cloud Server..."
./stop_server.sh
sleep 1
./start_server.sh
