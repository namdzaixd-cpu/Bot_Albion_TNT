# Implementation Plan: Chống Render Ngủ Đông & Xử Lý Triệt Để Lỗi "Bot Không Phản Hồi"

## 1. Kết quả chẩn đoán thực tế (08/12/2026)

Từ dữ liệu `system_logs`, heartbeat trên Supabase và kiểm toán toàn bộ mã nguồn `Bot_Albion_TNC` & `TNC-Chatbot`, xác định được **6 nguyên nhân gốc rễ**:

1. **Render Free tier ngủ đông (5 tiếng ngày 05/12 và 51 tiếng từ 06/12 đến 08/12):**
   - `Bot_Albion_TNC/bot/core/webserver.py` không có cơ chế self-ping và không có endpoint `/health` nhẹ.
   - Khi UptimeRobot bên ngoài dừng/lỗi, container bị Render spin down sau 15 phút idle.
2. **Watchdog bị vô hiệu hóa (`Bot_Albion_TNC/bot/main.py`):**
   - Trong `discord.py 2.7.1`, khi mất WebSocket (`bot.ws is None`), `bot.latency` trả về `float('nan')`, khiến điều kiện cũ `bot.latency == float('inf')` luôn là `False` và xóa bộ đếm `_dead_since`.
   - Event lắng nghe sai tên: `on_resume` thay vì `on_resumed`.
   - Watchdog chạy trên chính asyncio event loop nên khi event loop bị block/treo thì watchdog chết theo.
   - `self.tree.sync()` trong `setup_hook()` không bọc `try/except`, dễ làm sập bot nếu bị rate-limit khi restart nhanh.
3. **Zombie Process do Flask thread `daemon=False` (`Bot_Albion_TNC` & `TNC-Chatbot`):**
   - `Thread(target=_run).start()` là non-daemon; khi `bot.run()` crash, Flask vẫn giữ process sống và trả `200 OK` nên Render không bao giờ tự restart container → bot Discord chết im lìm vĩnh viễn.
   - Cổng web bị hardcode `5000` thay vì ưu tiên biến môi trường `PORT` của Render.
4. **Lỗi tranh chấp thread-safety Supabase `[Errno 11] Resource temporarily unavailable` (`db.py`):**
   - Một `supabase.Client` (HTTP/2 `httpx.Client` đồng bộ) dùng chung cho nhiều worker thread từ `asyncio.to_thread`, gây nổ `Errno 11` liên tục khi `sync.py`, `heartbeat`, `lastseen`, `system_logger` chạy đồng thời.
   - `bot/cogs/sync.py` gọi upsert từng channel/role một mỗi lần `on_ready` (kể cả khi reconnect) và upsert cả khi tên/loại channel không đổi.
5. **Thiếu Global Slash Command Error Handler (`bot.tree.on_error`):**
   - Exception chưa bắt trong slash command khiến Discord báo *"The application did not respond"*.
6. **Thiếu timeout HTTP & giới hạn hàng đợi log (`system_logger.py`, `onboarding.py`, `corebank.py`):**
   - `aiohttp.ClientSession()` không gắn timeout (mặc định 300s) có thể làm treo tác vụ.
   - `SystemLogger.log_queue` không giới hạn kích thước và `cls._is_consuming = False` không nằm trong `finally:`.

## 2. Thiết kế giải pháp

### A. `Bot_Albion_TNC`
1. **`bot/core/webserver.py`:**
   - Thêm endpoint `GET/HEAD /health` siêu nhẹ (không đọc disk), trả JSON trạng thái `status`, `ready`, `latency_ms`, `uptime_s`, `session_id`.
   - Dùng `PORT = int(os.getenv("PORT", "5000"))`, `threaded=True, use_reloader=False`, và `daemon=True` cho Flask thread.
   - Thêm `_self_ping` daemon thread (4 phút/lần, ưu tiên `SELF_PING_URL` → `RENDER_EXTERNAL_URL` → `https://<RENDER_EXTERNAL_HOSTNAME>`, bỏ qua khi chạy local/test, chỉ log khi lỗi).
2. **`bot/main.py`:**
   - Thay watchdog cũ bằng OS-thread watchdog độc lập event loop (`_gateway_watchdog_thread`), theo dõi đồng thời:
     - Nhịp event loop (`call_soon_threadsafe`) > 180s.
     - Mất kết nối Discord Gateway (`not math.isfinite(bot.latency)` hoặc đang disconnected liên tục) > 180s.
   - Đổi `on_resume` → `on_resumed`, thêm `on_connect`, bọc `try/except` cho `tree.sync`.
   - Thêm global `bot.tree.on_error` để không bao giờ để Discord treo *"Ứng dụng không phản hồi"*.
   - Fallback `os._exit(1)` sau 10s nếu `SIGTERM` không dừng được process bị treo.
3. **`bot/core/db.py`:**
   - Dùng `threading.local()` cấp riêng `supabase.Client` cho từng worker thread (vẫn giữ tương thích ngược nếu test gán `db._client` hoặc monkeypatch `db.get_client`).
   - Tự reset client của thread khi gặp lỗi transport/socket (`Errno 11`, `RemoteProtocolError`, `ReadError`, `ConnectError`).
   - Sửa log `_with_retry` không in *"retry sau ..."* ở lần thử cuối.
4. **`bot/cogs/sync.py`:**
   - Chạy đồng bộ guild đầy đủ 1 lần lúc khởi động (`_initial_sync_done`) bằng batch upsert (2 request thay vì ~150 request).
   - Chỉ upsert trong `on_guild_channel_update` / `on_guild_role_update` khi các trường lưu DB thực sự thay đổi.
5. **`bot/core/system_logger.py`, `bot/cogs/onboarding.py`, `bot/cogs/corebank.py`:**
   - Giới hạn `SystemLogger.log_queue` tối đa 500 bản ghi, gắn `ClientTimeout(total=10)`, đặt `_is_consuming = False` trong `finally:`.
   - Gắn `ClientTimeout(total=15)` cho `aiohttp.ClientSession` trong `onboarding.py` và `corebank.py` (giữ nguyên toàn bộ logic ledger CoreBank).
   - Không chạm `siphoned.py`, `werewolf.py`, `test_werewolf_logic.py`.
6. **Lớp bảo vệ ngoài Render (Đa lớp chống ngủ đông):**
   - `.github/workflows/keepalive.yml`: Cron phút lẻ mỗi 10 phút (`2,12,22,32,42,52 * * * *`) ping `https://bot-albion-tnc.onrender.com/health` (miễn phí 100% vì repo là Public) để tự đánh thức container nếu Render có restart/sleep đột xuất.
   - `scripts/keepalive-worker/`: Mẫu Cloudflare Worker gọn nhẹ + hướng dẫn nếu muốn gắn thêm lớp thứ 3.

### B. `TNC-Chatbot`
- Đồng bộ các sửa lỗi tương ứng ở `bot/core/webserver.py` (`daemon=True`, `PORT`, `/health` JSON, self-ping không spam log), `bot/main.py` (`on_resumed`, watchdog bắt cả gateway disconnect/`NaN`/`inf` + loop freeze, global `tree.on_error`), và `bot/core/db.py` (`threading.local()` chống `Errno 11`).

## 3. Tiêu chí kiểm chứng
- Viết bộ unit tests `bot/tests/test_reliability_anti_sleep.py` kiểm chứng toàn bộ các lỗi đã sửa.
- Chạy `python -m compileall -q bot` và `python -m pytest bot/tests -v` pass.
- Kiểm tra `git fetch` sạch, commit tiếng Việt đúng chuẩn (không đụng file `werewolf` chưa commit của user), push lên `origin/main` (và `TNC-Chatbot` `origin/master`).
- Kiểm chứng trực tiếp trên production sau khi Render auto-deploy: `GET https://bot-albion-tnc.onrender.com/health` trả `200` + `ready: true`, `system_logs` không còn lỗi `Errno 11`, heartbeat đập đều.
