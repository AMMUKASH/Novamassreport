<p align="center">
  <img src="https://files.catbox.moe/rk54x0.jpg" alt="NovaMss Report Bot Banner" width="480" />
</p>

<h1 align="center">NovaMss Report Bot</h1>

<p align="center">
  Modular Telegram reporting controller built with <b>Pyrogram</b>, <b>PyMongo</b>, and <b>Flask</b> — featuring persistent MongoDB Atlas sessions, public/private/invite link support, multi-message batching, live progress tracking, cancel controls, and human-like slow pacing.
</p>

---

## Key Features

* **Owner & Sudo Access Control:** Default owner access with `/addsudo`, `/delsudo`, and `/sudolist` management.
* **Interactive Session Login & DB Persistence:** Add Telegram accounts via `/login` (phone, OTP, and optional 2FA password) and store session strings and metadata in **MongoDB Atlas** without automatic deletion.
* **Account Inspector & Refresh:** Browse saved accounts with `/accounts` to view account details (`name`, `username`, `user_id`, `phone`, `password`, `session_string`) and run `/update_all` to refresh session states.
* **Flexible Target & Message Link Support:**
  * Supports `@username`, public links (`https://t.me/<username>`), private supergroup links (`https://t.me/c/<id>/<msg_id>`), and invite links (`https://t.me/+...` / `https://t.me/joinchat/...`).
  * Automatically attempts chat joining for public/invite links before resolving peers.
  * Accepts single or multiple message links (newline, space, or comma separated) or `-` to target the chat peer directly.
* **2-Column Reason Grid & Custom Report Text:** Choose from 11 report reason buttons (arranged in a 2-column grid with a `Cancel` button), then provide custom report text (or `-` for empty).
* **Slow Pacing & Live Batch Control:**
  * Configurable per-report delay (`8s–18s` default), periodic long pauses (`25s–45s` every `12` reports default), and inter-link breaks (`10s–20s` default).
  * Concurrent execution controlled via `asyncio.Semaphore` (`MAX_CONCURRENT_ACCOUNTS`).
  * Live status message counter updates with a **Cancel Batch** button to stop an active batch safely.
* **Render + Health Endpoint:** Built-in Flask thread exposing `/` and `/health` on `PORT` for external cron-job uptime pinging.

---

## Project Structure

```text
novamss-report-bot/
├── main.py
├── config.py
├── database.py
├── reasons.py
├── reporter.py
├── typography.py
├── web_server.py
├── requirements.txt
└── README.md
