# Security Hardening & Architecture Guide

This document outlines the security model, hardening measures, configuration options, and deployment architecture implemented in the **Family Cloud Server** for low-resource hardware (Samsung Galaxy M01 Core, 2 GB RAM, Android 10 Termux environment).

---

## 1. Environment & Architecture Overview

The Family Cloud Server is designed to operate securely in both local home network mode and future public internet deployment behind Cloudflare Tunnel.

```
                    [ Public Internet ]
                            │
               (HTTPS - TLS Termination)
                            │
                  [ Cloudflare Tunnel ]
                            │
               (Local Tunnel Connection)
                            │
           ┌────────────────┴────────────────┐
           │   Samsung Galaxy M01 Core       │
           │   Termux / Python 3.14 / Flask   │
           │   Listening on 0.0.0.0:5000     │
           └─────────────────────────────────┘
```

---

## 2. Security Protections Implemented

### 2.1 Secret Key & Session Security
- **SECRET_KEY Enforcement**: `SECRET_KEY` is loaded from environment variables (`.env`). Production mode (`FLASK_ENV=production`) will fail at startup if a strong secret (minimum 16 random characters) is missing or left as a default placeholder.
- **Session Cookie Flags**:
  - `SESSION_COOKIE_HTTPONLY=True`: Prevents client-side JavaScript access to session cookies (mitigates XSS cookie theft).
  - `SESSION_COOKIE_SAMESITE=Lax`: Prevents cross-site request cookie sending for third-party GET requests.
  - `SESSION_COOKIE_SECURE`: Driven by `SESSION_COOKIE_SECURE` environment variable (`false` in local HTTP development, `true` in production HTTPS).

### 2.2 CSRF (Cross-Site Request Forgery) Protection
- All state-changing HTTP methods (`POST`, `PUT`, `DELETE`, `PATCH`) require a cryptographically secure session-bound CSRF token (`csrf_token`).
- HTML forms render hidden inputs: `<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">`.
- Requests with missing or invalid CSRF tokens are rejected with HTTP 400 (`CSRF token missing or invalid`).
- All `GET` routes are strictly read-only and perform no state mutations.

### 2.3 Authentication & Password Security
- **Password Hashing**: Passwords are hashed using Werkzeug's secure PBKDF2/SHA256 password hashing.
- **Storage**: Plaintext passwords, reversible encryptions, or session cookie secrets are never stored in databases, printed in logs, or exposed via endpoints.
- **User Enumeration Defense**: Login failure returns a generic message (`Invalid username or password`) whether the username is missing, password is wrong, or account is deactivated.

### 2.4 Brute-Force Rate Limiting
- **In-Memory Lockout**: Tracks failed login attempts per client IP (`MAX_LOGIN_ATTEMPTS`, default 5).
- **Lockout Duration**: Reaching the limit locks out the IP for `LOGIN_LOCKOUT_SECONDS` (default 300 seconds / 5 minutes), returning HTTP 429 (`Too many failed login attempts`).
- **Resource Footprint**: Operates in-memory with automatic cleanup; requires no Redis or external database workload (safe for 2 GB RAM).
- **Reset**: Successful authentication clears the failed attempt counter for that IP.

### 2.5 Security Headers & Clickjacking Protection
All HTTP responses include:
- `Content-Security-Policy`: `default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; object-src 'none'; frame-ancestors 'self';`
- `X-Frame-Options: SAMEORIGIN`: Prevents framing and clickjacking attacks.
- `X-Content-Type-Options: nosniff`: Prevents MIME-sniffing execution of uploaded files.
- `Referrer-Policy: strict-origin-when-cross-origin`: Controls referrer leakage.

### 2.6 File Upload & Access Authorization
- **Path Traversal Protection**: All file paths are strictly validated using `validate_safe_path()` to ensure canonical target paths stay within user storage boundaries (`storage/users/<user_id>/`). Prevents `../`, `..\`, absolute path, and null-byte (`\x00`) injections.
- **Filename Sanitization**: Uploaded filenames are sanitized using `secure_filename()` combined with unique UUID prefixes to prevent filesystem collisions and path hijacking.
- **IDOR Protection**: All file and folder operations (`/files/download/<id>`, `/files/delete/<id>`, `/files/rename/<id>`, `/folders/delete/<id>`, `/media/view/<id>`) enforce strict SQLite ownership checks against `session['user_id']`.

### 2.7 Host Header Validation & Reverse Proxy
- **ALLOWED_HOSTS**: Restricts acceptable `Host` headers (`localhost`, `127.0.0.1`, `192.168.1.14`, `cloud.speakme.in`). Untrusted Host headers are rejected with HTTP 400.
- **ProxyFix**: When `USE_PROXY=true` is set (e.g. behind Cloudflare Tunnel), Werkzeug's `ProxyFix` correctly interprets forwarded headers (`X-Forwarded-For`, `X-Forwarded-Proto`).

### 2.8 Minimal Health Endpoint
- `/health` exposes zero diagnostic, version, path, environment, or database details.
- Returns only: `{"status": "ok"}`.

---

## 3. Environment Variable Reference

| Variable Name | Local Dev Default | Production (Cloudflare) | Description |
|---|---|---|---|
| `SECRET_KEY` | `dev-secret-key...` | `random-64-char-hex-string` | Secret key for session signing (REQUIRED in prod) |
| `FLASK_ENV` | `development` | `production` | App mode (`development` or `production`) |
| `PORT` | `5000` | `5000` | Local web server listening port |
| `PUBLIC_HOSTNAME` | `cloud.speakme.in` | `cloud.speakme.in` | Official public domain name |
| `SESSION_COOKIE_SECURE` | `false` | `true` | Enforces HTTPS-only cookies |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,192.168.1.14,cloud.speakme.in` | `cloud.speakme.in` | Valid Host headers permitted by server |
| `MAX_LOGIN_ATTEMPTS` | `5` | `5` | Failed attempts before lockout |
| `LOGIN_LOCKOUT_SECONDS` | `300` | `300` | Lockout period in seconds |
| `USE_PROXY` | `false` | `true` | Enable ProxyFix middleware for Cloudflare Tunnel |

---

## 4. Local Development vs. Public Internet Deployment

### Local Development Mode
- URL: `http://192.168.1.14:5000`
- `SESSION_COOKIE_SECURE=false` (allows cookies over HTTP)
- `USE_PROXY=false`
- `FLASK_ENV=development`

### Public Internet Deployment (Cloudflare Tunnel)
- URL: `https://cloud.speakme.in`
- Cloudflare terminates public TLS/HTTPS.
- Port 5000 is **NOT** exposed directly to the internet.
- `.env` settings:
  ```env
  FLASK_ENV=production
  SECRET_KEY=<strong-random-secret>
  PUBLIC_HOSTNAME=cloud.speakme.in
  SESSION_COOKIE_SECURE=true
  ALLOWED_HOSTS=cloud.speakme.in
  USE_PROXY=true
  ```

---

## 5. Security Limitations & Design Trade-offs

- **Memory Rate Limiting**: Rate limits reset if the server restarts. Designed intentionally without Redis to fit inside 2 GB RAM.
- **Inline CSS/JS**: Simple inline styles are allowed in CSP (`'unsafe-inline'`) to maintain single-file template simplicity without heavy build tooling.
