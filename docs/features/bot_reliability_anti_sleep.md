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
    "ready": true,
    "latency_ms": 210,
    "uptime_s": 3612.4,
    "session_id": 8243
  }
  ```
- Tự động đọc cổng `PORT` từ biến môi trường Render (`int(os.getenv("PORT", "5000"))`), bật `threaded=True, use_reloader=False`.
- **Chống Zombie Process:** Flask thread chạy ở chế độ **`daemon=True`** kết hợp với `try/except BaseException` + `os._exit(1)` trong `bot/main.py`. Khi `bot.run()` gặp lỗi chí mạng hoặc bị Watchdog dừng, toàn bộ process thoát ngay để Render tự động khởi động lại container (thay vì Flask non-daemon giữ process sống giả trả `200 OK` trong khi bot Discord đã chết).

---

## 3. OS-Thread Watchdog & Global Slash Error Handler (`bot/main.py`)

- **OS-Thread Watchdog (`_gateway_watchdog_loop`):** Chạy trên OS thread độc lập khỏi asyncio event loop, kiểm tra mỗi `15s` và tự restart nếu vượt ngưỡng `180s`:
  1. **Treo Event Loop:** Gửi callback `_tick()` qua `bot.loop.call_soon_threadsafe`; nếu loop không xử lý quá `180s` → restart.
  2. **Đứt/Kẹt Discord Gateway:** Kiểm tra `not math.isfinite(bot.latency)` (bắt đúng cả `float('nan')` khi `bot.ws is None` lẫn `float('inf')`), `not bot.is_ready()`, hoặc cờ `_gateway_disconnected_since` (đặt tại `on_disconnect`, xóa tại `on_connect`, `on_resumed`, `on_ready`).
  3. **Cơ chế thoát chắc chắn:** Bắn `SIGTERM` kèm luồng dự phòng `os._exit(1)` sau `10s` phòng trường hợp socket/thread chặn `SIGTERM`.
- **An toàn `setup_hook()`:** Bọc `try/except` quanh `self.tree.sync(guild=guild)` để tránh rate-limit 429 làm sập bot khi restart nhanh.
- **Global Error Handler (`@bot.tree.error`):** Mọi ngoại lệ chưa được bắt trong slash command đều được log và trả thông báo ephemeral thân thiện (tự chọn `followup.send` hoặc `response.send_message`), loại bỏ lỗi *"Ứng dụng không phản hồi"*.

---

## 4. Thread-Safety DB, Tối Ưu Sync & HTTP Timeouts

- **Supabase Thread-Local (`bot/core/db.py`):** Cấp riêng `supabase.Client` cho từng worker thread qua `threading.local()`, triệt tiêu hoàn toàn lỗi `[Errno 11] Resource temporarily unavailable` do nhiều thread `asyncio.to_thread` dùng chung một `httpx` HTTP/2 client đồng bộ. Tự động đóng và tạo mới client của thread khi phát hiện lỗi transport/socket.
- **Tối ưu `bot/cogs/sync.py`:** Đồng bộ đầy đủ channels & roles **1 lần duy nhất** lúc khởi động bằng **batch upsert** (2 request thay vì ~150 request tuần tự); bỏ qua event `on_guild_channel_update` / `on_guild_role_update` khi các trường lưu DB không thay đổi.
- **Chống treo & OOM (`system_logger.py`, `onboarding.py`, `corebank.py`):**
  - Giới hạn `SystemLogger.log_queue` tối đa `500` dòng, đặt `_is_consuming = False` trong `finally:`, thêm `ClientTimeout(total=10)` cho Discord webhook.
  - Gắn timeout `15s` cho các lệnh gọi HTTP tới Albion API (`onboarding.py`) và UnbelievaBoat API (`corebank.py`, giữ nguyên toàn bộ ledger state machine).
