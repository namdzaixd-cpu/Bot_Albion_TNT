# Task List: Zero-Touch Self-Healing Toàn Diện (Phương án B)

- [x] Lập và được duyệt Implementation Plan (`implementation_plan_zero_touch_self_healing.md`)
- [x] Nâng cấp `Bot_Albion_TNC/bot/main.py` (Watchdog 3 tầng `_last_recv/_last_ack`, Soft/Hard Heal 2 nấc, Smart Slash Sync, Stale Component Auto-Recovery)
- [x] Mở rộng `Bot_Albion_TNC/bot/core/webserver.py` (`/health` trả thêm `healthy`, `rx_age_s`, `loop_lag_s`, `soft_heals`)
- [x] Nâng cấp `.github/workflows/keepalive.yml` (External Auto-Healer qua `RENDER_DEPLOY_HOOK_URL`, cooldown 20p, cảnh báo Discord)
- [x] Tạo `.github/workflows/keep-actions-active.yml` (chống GitHub tắt cron sau 60 ngày)
- [x] Cập nhật `scripts/keepalive-worker/worker.js` & `README.md` đồng bộ logic Auto-Healer
- [x] Đồng bộ Self-Healing sang `TNC-Chatbot/bot/main.py` và `TNC-Chatbot/bot/core/webserver.py`
- [x] Bổ sung unit tests cho cả 2 repo và chạy `compileall` + `pytest`
- [x] Cập nhật tài liệu `docs/features/`, `docs/timeline.md` và lưu trữ artifacts vào `docs/tasks/2026-12-09_zero_touch_self_healing/`
- [x] `git fetch`, commit tiếng Việt, push lên cả 2 repo và xác minh live `/health` + Supabase
