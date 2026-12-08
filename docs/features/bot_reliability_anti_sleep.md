# Cơ chế Chống Render Ngủ Đông & Xử Lý Lỗi "Bot Không Phản Hồi"

Tài liệu mô tả kiến trúc phòng thủ đa lớp được bổ sung ngày **08/12/2026** trên cả **`Bot_Albion_TNC`** (bot chính) và **`TNC-Chatbot`** (bot AI) nhằm triệt tiêu hoàn toàn tình trạng Render Free tier ngủ đông (spin-down) và lỗi bot câm / treo / *"The application did not respond"*.

---

## 1. Kiến trúc Chống Render Ngủ Đông (3 lớp)

Render Free tier sẽ tắt container sau **15 phút** không có inbound HTTP traffic. Hệ thống sử dụng **3 lớp kết hợp**:

1. **Lớp 1 — Self-Ping tích hợp (`bot/core/webserver.py`):**
   - Mỗi **4 phút (`240s`)**, daemon thread `_self_ping` gửi `GET <public_url>/health` (timeout `10s`) đi qua Render Load Balancer để reset bộ đếm idle 15 phút.
   - Thứ tự xác định URL: `SELF_PING_URL` → `RENDER_EXTERNAL_URL + /health` → `https://<RENDER_EXTERNAL_HOSTNAME>/health` → tự động tắt khi chạy local/test.
   - Chỉ ghi log khi có lỗi (không spam bảng `system_logs`).
2. **Lớp 2 — GitHub Actions Keep-Alive (`.github/workflows/keepalive.yml`):**
   - Chạy cron phút lẻ mỗi **10 phút** (`2,12,22,32,42,52 * * * *`) gọi `curl` vào `https://bot-albion-tnc.onrender.com/health` (miễn phí 100% vì repo ở chế độ Public).
   - Vai trò: đánh thức lại container tự động nếu Render khởi động lại hoặc tắt container đột xuất trong lúc self-ping không chạy.
3. **Lớp 3 — Cloudflare Worker (Tùy chọn, `scripts/keepalive-worker/`):**
   - Script mẫu sẵn sàng deploy miễn phí (100.000 req/ngày) ping song song cả 2 bot mỗi 5 phút kèm cảnh báo Discord Webhook.

---

## 2. Endpoint `/health` & Chống Zombie Process (`bot/core/webserver.py`)

- Route `GET/HEAD /health` không đọc file disk, trả JSON kèm `Cache-Control: no-store`:
  ```json
  {
    "status": "ok",
    "healthy": true,
    "ready": true,
    "latency_ms": 210,
    "rx_age_s": 12.4,
    "loop_lag_s": 0.01,
    "soft_heals": 0,
    "uptime_s": 3612.4,
    "session_id": 8243
  }
  ```
- `healthy` chỉ là `true` khi `ready == true`, không ở trạng thái disconnect, `latency_ms` hữu hạn, `loop_lag_s < 60s` và `rx_age_s < 180s` (bắt chính xác WebSocket half-open zombie).
- Tự động đọc cổng `PORT` từ biến môi trường Render (`int(os.getenv("PORT", "5000"))`), bật `threaded=True, use_reloader=False`.
- **Chống Zombie Process:** Flask thread chạy ở chế độ **`daemon=True`** kết hợp với `try/except BaseException` + `os._exit(1)` trong `bot/main.py`.

---

## 3. Zero-Touch Self-Healing: Watchdog 3 tầng, Phục hồi 2 nấc, Smart Sync & Stale Recovery (`bot/main.py`)

- **OS-Thread Watchdog 3 tầng (`_gateway_watchdog_loop`):** Chạy trên OS thread độc lập khỏi asyncio event loop, kiểm tra mỗi `15s`:
  1. **Treo Event Loop (`>= 180s`):** Gửi `_tick()` qua `bot.loop.call_soon_threadsafe` → Hard Restart ngay (`SIGTERM` + fallback `os._exit(1)` sau 10s).
  2. **Đứt/Kẹt hoặc Half-Open Zombie Discord Gateway:** Kiểm tra đồng thời `on_disconnect`, `not bot.is_ready()`, `not math.isfinite(bot.latency)` (bắt `NaN` và `inf`), và **tuổi gói WebSocket thực `rx_age_s`** đọc trực tiếp từ `ws._keep_alive._last_recv` / `_last_ack` (0 chi phí CPU/RAM).
  3. **Phục hồi 2 nấc (Anti-Restart-Storm):**
     - **Nấc 1 (`>= 180s`) — Soft Heal:** Đóng & nối lại WebSocket (`ws.close(code=4000)`) ngay trong process, giữ nguyên cache RAM và không chạy lại `tree.sync`.
     - **Nấc 2 (`>= 300s`) — Hard Restart:** Chỉ khởi động lại container nếu Nấc 1 không cứu được.
- **Smart Slash Command Sync (`_sync_commands_if_needed`):**
  - Tính SHA-256 hash danh sách lệnh và lưu trong `tnc_command_sync_v1.json` (Supabase `json_storage`).
  - Khi restart mà danh sách lệnh không đổi (và không đặt `FORCE_COMMAND_SYNC=1`) → bỏ qua `tree.sync()`, giúp bot sẵn sàng trong vài giây và chống rate-limit 429.
- **Stale Component Auto-Recovery (`on_interaction`):**
  - Theo dõi tương tác `Button`/`Select`: nếu sau `1.8s` chưa có View nào phản hồi (`not interaction.response.is_done()`), tự gửi thông báo ephemeral hướng dẫn dùng bảng mới nhất thay vì để Discord báo lỗi *"Ứng dụng không phản hồi"*.
- **External Auto-Healer & Anti-60-Day Cron:**
  - `.github/workflows/keepalive.yml`: Kiểm tra `/health` (xác nhận 2 lần cách nhau 25s). Nếu lỗi HTTP hoặc `healthy: false` (`uptime_s >= 120s`) → tự động gọi `RENDER_DEPLOY_HOOK_URL` (cooldown 20 phút) và bắn cảnh báo qua `DISCORD_ALERT_WEBHOOK` (nếu cấu hình).
  - `.github/workflows/keep-actions-active.yml`: Chạy ngày mùng 1 hàng tháng cập nhật `.github/keepalive-pulse` (`[skip ci]`) chống GitHub tắt cron sau 60 ngày không có commit mới.

---

## 4. Thread-Safety DB, Tối Ưu Sync & HTTP Timeouts

- **Supabase Thread-Local (`bot/core/db.py`):** Cấp riêng `supabase.Client` cho từng worker thread qua `threading.local()`, triệt tiêu hoàn toàn lỗi `[Errno 11] Resource temporarily unavailable` do nhiều thread `asyncio.to_thread` dùng chung một `httpx` HTTP/2 client đồng bộ. Tự động đóng và tạo mới client của thread khi phát hiện lỗi transport/socket.
- **Tối ưu `bot/cogs/sync.py`:** Đồng bộ đầy đủ channels & roles **1 lần duy nhất** lúc khởi động bằng **batch upsert** (2 request thay vì ~150 request tuần tự); bỏ qua event `on_guild_channel_update` / `on_guild_role_update` khi các trường lưu DB không thay đổi.
- **Chống treo & OOM (`system_logger.py`, `onboarding.py`, `corebank.py`):**
  - Giới hạn `SystemLogger.log_queue` tối đa `500` dòng, đặt `_is_consuming = False` trong `finally:`, thêm `ClientTimeout(total=10)` cho Discord webhook.
  - Gắn timeout `15s` cho các lệnh gọi HTTP tới Albion API (`onboarding.py`) và UnbelievaBoat API (`corebank.py`, giữ nguyên toàn bộ ledger state machine).
