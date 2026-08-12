# Family Cloud Server — Termux Deployment & Operations Guide

This guide details the deployment architecture, server control scripts, automated GitHub polling daemon, battery optimization, and troubleshooting steps for running **Family Cloud Server** on a **Samsung Galaxy M01 Core** inside **Termux**.

---

## 1. System Overview

- **Hardware**: Samsung Galaxy M01 Core (2 GB RAM, Android 10)
- **Runtime Environment**: Termux
- **Python Version**: 3.14.6
- **Database**: SQLite (`family_cloud.db`)
- **Storage Location**: `storage/users/<user_id>/`
- **Deployment Mode**: Lightweight periodic GitHub polling (No public IP, domain, or inbound webhooks required)

---

## 2. Termux Initial Setup Commands

Run the following commands inside Termux on the Samsung device:

```bash
# Update Termux packages
pkg update && pkg upgrade -y

# Install required dependencies
pkg install python git curl -y

# Clone repository
git clone https://github.com/youm-07/Family-Cloud-Server.git
cd Family-Cloud-Server

# Make control scripts executable
chmod +x start_server.sh stop_server.sh restart_server.sh deploy.sh auto_deploy.sh

# Install Python requirements
python -m pip install -r requirements.txt

# Initialize database and first admin account
python init_db.py
python init_admin.py
```

---

## 3. Server Management Commands

| Action | Command | Description |
| :--- | :--- | :--- |
| **Start Server** | `./start_server.sh` | Launches Flask in background (`nohup`), tracks PID in `server.pid`, logs to `logs/app.log`. |
| **Stop Server** | `./stop_server.sh` | Reads `server.pid` and gracefully terminates the Flask process. |
| **Restart Server** | `./restart_server.sh` | Calls `stop_server.sh` followed by `start_server.sh`. |
| **Manual Deployment** | `./deploy.sh` | Checks GitHub for new commits, pulls changes, updates dependencies if needed, restarts Flask, and verifies `/health`. |
| **Automatic Deploy Daemon** | `./auto_deploy.sh &` | Runs background polling every 5 minutes (300 seconds). |

---

## 4. How Automatic Deployment Works

1. **Safety Check**: `deploy.sh` verifies `git status --porcelain` is clean. If uncommitted local source edits exist, deployment aborts to avoid code loss.
2. **Commit Comparison**: Executes `git fetch origin main` and compares local `HEAD` hash with `origin/main`.
3. **Selective Dependency Updates**: If `requirements.txt` was modified between commits, `python -m pip install -r requirements.txt` is run automatically.
4. **Data Protection**: `storage/`, `family_cloud.db`, and `.env` are listed in `.gitignore` and are **never deleted or overwritten**.
5. **Health Check & Rollback**:
   - After restart, `deploy.sh` queries `http://127.0.0.1:5000/health`.
   - If `/health` fails or times out, `deploy.sh` automatically performs `git reset --hard <previous_commit>` and restores the working server state.

---

## 5. Viewing Logs

- **Application Logs**:
  ```bash
  tail -f logs/app.log
  ```
- **Deployment Logs**:
  ```bash
  tail -f logs/deploy.log
  ```

---

## 6. Android Battery & Background Execution Optimization

To prevent Android 10 from killing Termux background processes:

1. **Disable Battery Optimization**:
   - Go to Android **Settings** -> **Apps** -> **Termux**.
   - Select **Battery** -> Change to **Unrestricted** (or turn off battery optimization).
2. **Acquire Termux Wake Lock**:
   - Inside Termux, swipe down the notification bar or run:
     ```bash
     termux-wake-lock
     ```
   - This keeps the CPU awake while the phone screen is off.

---

## 7. Auto-Start After Device Reboot

To automatically launch Family Cloud Server when the Samsung phone boots:

1. Install **Termux:Boot** add-on APK on the Samsung device.
2. Create the boot directory inside Termux:
   ```bash
   mkdir -p ~/.termux/boot
   ```
3. Create `~/.termux/boot/start-family-cloud.sh`:
   ```bash
   #!/usr/bin/sh
   termux-wake-lock
   cd ~/Family-Cloud-Server
   ./start_server.sh
   ./auto_deploy.sh &
   ```
4. Make script executable:
   ```bash
   chmod +x ~/.termux/boot/start-family-cloud.sh
   ```

---

## 8. GitHub Private Repository Authentication (Optional)

If the GitHub repository becomes private in the future:
1. Generate a Personal Access Token (PAT) with `repo` read permissions on GitHub.
2. Store credentials safely in Git credentials store inside Termux:
   ```bash
   git config --global credential.helper store
   git pull origin main
   ```
3. Enter your GitHub username and Personal Access Token when prompted once.
4. Token will be stored securely in `~/.git-credentials` (outside the repository codebase). Never commit tokens or secrets to source code.
