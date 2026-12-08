# Walkthrough: Kiến Trúc Zero-Touch Self-Healing Toàn Diện (Phương án B)

## 1. Các hạng mục đã triển khai

### A. `Bot_Albion_TNC` (Bot chính)
- **`bot/main.py`:**
  - **Đo nhịp WebSocket thật (`_get_socket_rx_age`):** đọc trực tiếp `ws._keep_alive._last_recv` và `_last_ack` của `discord.py` (0 CPU/RAM thừa) để phát hiện WebSocket half-open zombie.
  - **Tự phục hồi 2 nấc:** Nấc 1 **Soft Heal** (ở `180s`) đóng/nối lại WebSocket (`code 4000`) không làm mất cache RAM; Nấc 2 **Hard Restart** (ở `300s`, hoặc `180s` nếu Event Loop treo cứng) bắn `SIGTERM` + fallback `os._exit(1)`.
  - **Smart Slash Command Sync (`_sync_commands_if_needed`):** lưu SHA-256 chữ ký lệnh vào `tnc_command_sync_v1.json` trên Supabase; bỏ qua `tree.sync` khi danh sách lệnh không đổi (có `FORCE_COMMAND_SYNC=1` để ép sync khi cần).
  - **Stale Component Auto-Recovery (`on_interaction`):** tự phát hiện nút/menu cũ không còn View nào nhận sau `1.8s` và phản hồi ephemeral thân thiện thay vì để Discord treo *"Ứng dụng không phản hồi"*.
- **`bot/core/webserver.py`:** Mở rộng `GET/HEAD /health` trả đầy đủ `healthy`, `ready`, `latency_ms`, `rx_age_s`, `loop_lag_s`, `soft_heals`, `uptime_s`, `session_id`.
- **`.github/workflows/keepalive.yml`:** Nâng cấp thành **External Auto-Healer** xác nhận 2 lần cách nhau 25s; nếu lỗi HTTP hoặc `healthy: false` (`uptime_s >= 120s`), tự động gọi `RENDER_DEPLOY_HOOK_URL` (cooldown 20 phút chống lặp) và gửi cảnh báo `DISCORD_ALERT_WEBHOOK` (tùy chọn).
- **`.github/workflows/keep-actions-active.yml`:** Tự động ghi `.github/keepalive-pulse` (`[skip ci]`) vào ngày mùng 1 hàng tháng để chống GitHub tắt cron sau 60 ngày không có commit mới.
- **`scripts/keepalive-worker/worker.js` & `README.md`:** Đồng bộ logic Auto-Healer và sửa cú pháp comment ES module.

### B. `TNC-Chatbot`
- Đồng bộ đầy đủ Watchdog 3 tầng + Soft/Hard Heal + Smart Slash Sync + Stale Component Auto-Recovery + `/health` mở rộng trên `bot/main.py` và `bot/core/webserver.py`.

## 2. Kết quả kiểm thử
- `python -m compileall -q bot`: PASS (`EXIT 0`) trên cả 2 repo.
- `Bot_Albion_TNC`: **143 passed, 0 failed** (kèm 5 test mới cho half-open zombie, Soft Heal hồi phục không cần restart, Soft → Hard escalation, Smart Slash Sync, và Stale Component Auto-Recovery).
- `TNC-Chatbot`: **13/13 passed**.
- Kiểm tra cú pháp ES module `scripts/keepalive-worker/worker.js` (`node --input-type=module --check`) và AST Python trong `.github/workflows/keepalive.yml`: **PASS**.
