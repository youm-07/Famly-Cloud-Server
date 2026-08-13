#!/bin/bash
# deploy.sh - Automatic GitHub Deployment & Health Check with Rollback for Termux

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

LOG_DIR="logs"
DEPLOY_LOG="$LOG_DIR/deploy.log"
HEALTH_URL="http://127.0.0.1:5000/health"
BRANCH="main"

mkdir -p "$LOG_DIR"

log_msg() {
    local TIMESTAMP=$(date "+%Y-%m-%d %H:%M:%S")
    echo "[$TIMESTAMP] $1" | tee -a "$DEPLOY_LOG"
}

log_msg "=== Starting Deployment Check ==="

# 1. Verify Git working tree cleanliness (prevent overwriting local modifications)
if [ -n "$(git status --porcelain)" ]; then
    log_msg "WARNING: Local tracked changes detected in working tree. Aborting deployment for safety."
    git status --short >> "$DEPLOY_LOG"
    exit 1
fi

PREV_COMMIT=$(git rev-parse HEAD)
log_msg "Current Commit: $PREV_COMMIT"

# 2. Fetch updates from GitHub
git fetch origin "$BRANCH" 2>> "$DEPLOY_LOG"
if [ $? -ne 0 ]; then
    log_msg "ERROR: Failed to fetch from origin/$BRANCH. Check network connectivity."
    exit 1
fi

REMOTE_COMMIT=$(git rev-parse "origin/$BRANCH")
log_msg "Remote Commit:  $REMOTE_COMMIT"

if [ "$PREV_COMMIT" = "$REMOTE_COMMIT" ]; then
    log_msg "No new commits detected. Server is up-to-date."
    exit 0
fi

log_msg "New commit detected. Proceeding with deployment ($PREV_COMMIT -> $REMOTE_COMMIT)..."

# 3. Check if requirements.txt changed
REQ_CHANGED=0
if git diff --name-only "$PREV_COMMIT" "$REMOTE_COMMIT" | grep -q "requirements.txt"; then
    REQ_CHANGED=1
    log_msg "requirements.txt modification detected."
fi

# 4. Safely pull changes
git pull origin "$BRANCH" >> "$DEPLOY_LOG" 2>&1
if [ $? -ne 0 ]; then
    log_msg "ERROR: Git pull failed."
    exit 1
fi

# 5. Update dependencies if required
if [ $REQ_CHANGED -eq 1 ]; then
    log_msg "Installing updated Python dependencies..."
    python -m pip install -r requirements.txt >> "$DEPLOY_LOG" 2>&1
    if [ $? -ne 0 ]; then
        log_msg "WARNING: Dependency installation emitted warnings/errors. Continuing deployment..."
    fi
fi

# 6. Run database migrations / safe init
log_msg "Running database schema check / init..."
python init_db.py >> "$DEPLOY_LOG" 2>&1

# 7. Restart Flask server
log_msg "Restarting Flask server..."
./restart_server.sh >> "$DEPLOY_LOG" 2>&1

# 8. Post-deployment Health Check
sleep 3
HEALTH_STATUS=$(curl -s --max-time 5 "$HEALTH_URL" | grep '"status": "ok"')

if [ -n "$HEALTH_STATUS" ]; then
    log_msg "SUCCESS: Deployment completed successfully! Health check OK."
    exit 0
else
    log_msg "CRITICAL ERROR: Post-deployment health check failed at $HEALTH_URL!"
    log_msg "Initiating automatic rollback to previous commit $PREV_COMMIT..."

    git reset --hard "$PREV_COMMIT" >> "$DEPLOY_LOG" 2>&1
    python init_db.py >> "$DEPLOY_LOG" 2>&1
    ./restart_server.sh >> "$DEPLOY_LOG" 2>&1
    
    sleep 3
    ROLLBACK_HEALTH=$(curl -s --max-time 5 "$HEALTH_URL" | grep '"status": "ok"')
    if [ -n "$ROLLBACK_HEALTH" ]; then
        log_msg "ROLLBACK SUCCESSFUL: Server restored to previous working version ($PREV_COMMIT)."
    else
        log_msg "FATAL: Rollback executed, but health check is still failing. Manual intervention required."
    fi
    exit 1
fi
