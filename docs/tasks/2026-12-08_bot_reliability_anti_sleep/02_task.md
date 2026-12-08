# Task List: Bot Reliability & Anti-Sleep Hardening

- [x] Kiểm toán tình trạng live (Render URL, Supabase heartbeats, `system_logs` 14 ngày)
- [x] Kiểm toán mã nguồn toàn bộ `bot/core/` và `bot/cogs/` cho `Bot_Albion_TNC` và `TNC-Chatbot`
- [x] Lập Implementation Plan chi tiết (`implementation_plan_bot_reliability.md`)
- [x] Hardening `Bot_Albion_TNC/bot/core/webserver.py` (`/health`, `PORT`, `daemon=True`, `_self_ping`)
- [x] Hardening `Bot_Albion_TNC/bot/main.py` (OS-thread watchdog, `math.isfinite`, `on_resumed`/`on_connect`, `tree.sync` safe, global `tree.on_error`)
- [x] Fix thread-safety `Bot_Albion_TNC/bot/core/db.py` (`threading.local()`, auto-reset client on transport error)
- [x] Tối ưu `Bot_Albion_TNC/bot/cogs/sync.py` (batch sync 1 lần + skip unchanged channel/role updates)
- [x] Fix `SystemLogger` queue cap + `finally` + HTTP timeouts (`system_logger.py`, `onboarding.py`, `corebank.py`)
- [x] Thêm `.github/workflows/keepalive.yml` (lớp ping ngoài Render miễn phí) & `scripts/keepalive-worker/` (Cloudflare Worker mẫu)
- [x] Đồng bộ fix tương tự cho `TNC-Chatbot` (`webserver.py`, `main.py`, `db.py`, `tests/test_reliability.py`)
- [x] Viết unit tests (`test_reliability_anti_sleep.py`) và chạy toàn bộ `compileall` + `pytest`
- [x] Cập nhật `docs/features/`, `docs/timeline.md`, lưu trữ artifacts vào `docs/tasks/2026-12-08_bot_reliability_anti_sleep/`
- [ ] `git fetch`, commit tiếng Việt, push lên remote và xác minh live trên Render + Supabase
