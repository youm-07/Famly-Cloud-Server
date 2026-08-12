#!/bin/bash
# auto_deploy.sh - Background polling daemon for automatic GitHub deployments (Termux compatible)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Configurable polling interval in seconds (default: 300 seconds / 5 minutes)
INTERVAL=${POLL_INTERVAL:-300}

echo "Starting Family Cloud Auto-Deploy Daemon (Polling interval: ${INTERVAL}s)..."

while true; do
    ./deploy.sh
    sleep "$INTERVAL"
done
