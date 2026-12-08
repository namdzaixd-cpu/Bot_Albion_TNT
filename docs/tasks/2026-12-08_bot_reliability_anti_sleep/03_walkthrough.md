# Walkthrough: Xử Lý Triệt Để Lỗi Render Ngủ Đông & "Bot Không Phản Hồi"

## 1. Tóm tắt chẩn đoán thực tế
- **Render ngủ đông dài hạn:** `system_logs` trên Supabase ghi nhận bot chính `TeeEnTee#7842` ngủ **5 tiếng** tối 05/12 (`15:00 → 20:00 UTC`) và **51 tiếng** từ 06/12 đến 08/12 (`13:25 UTC 06/12 → 16:24 UTC 08/12`) do thiếu self-ping trong `webserver.py` khi UptimeRobot ngoài ngừng ping.
- **Watchdog mất tác dụng khi đứt WebSocket:** `discord.py 2.7.1` trả `bot.latency = float('nan')` khi `bot.ws is None`, làm điều kiện cũ `bot.latency == float('inf')` luôn `False`; đồng thời tên event cũ bị sai (`on_resume` thay vì `on_resumed`) và watchdog chạy ngay trên event loop.
- **Zombie Process khi bot crash:** Flask chạy non-daemon (`daemon=False`) nên nếu `bot.run()` chết, HTTP vẫn trả `200 OK` khiến Render không bao giờ tự restart.
- **Bão lỗi `[Errno 11] Resource temporarily unavailable`:** Hàng chục lỗi/ngày trong `system_logs` do dùng chung 1 `supabase.Client` đồng bộ cho nhiều worker thread `asyncio.to_thread`, cộng với `sync.py` gọi ~150 upsert tuần tự mỗi lần `on_ready`.
- **Thiếu Global Slash Error Handler & HTTP Timeouts:** Ngoại lệ chưa bắt trong slash command để Discord treo *"Ứng dụng không phản hồi"*; một số `aiohttp.ClientSession` thiếu timeout và `SystemLogger.log_queue` không giới hạn kích thước.

## 2. Các thay đổi đã thực hiện

### `Bot_Albion_TNC`
- `bot/core/webserver.py`: Thêm `GET/HEAD /health` JSON siêu nhẹ, đọc `PORT` env, đặt `daemon=True`, thêm daemon `_self_ping` 4 phút/lần (`SELF_PING_URL` / `RENDER_EXTERNAL_URL` / `RENDER_EXTERNAL_HOSTNAME`).
- `bot/main.py`: Chuyển Watchdog sang OS thread độc lập event loop giám sát cả **Event Loop freeze** lẫn **Gateway disconnect / `NaN` / `inf`** (> 180s) kèm fallback `os._exit(1)`; sửa `on_resumed` + `on_connect`; bọc `try/except` cho `tree.sync`; thêm `@bot.tree.error` toàn cục; thêm `try/except BaseException` thoát process sạch trong `__main__`.
- `bot/core/db.py`: Cấp riêng `supabase.Client` theo từng thread bằng `threading.local()` + tự động đóng/reset client khi gặp lỗi transport/socket (`Errno 11`, `RemoteProtocolError`, `ReadError`, `ConnectError`).
- `bot/cogs/sync.py`: Batch upsert channels & roles 1 lần duy nhất khi khởi động + bỏ qua update khi dữ liệu không thay đổi.
- `bot/core/system_logger.py`, `bot/cogs/onboarding.py`, `bot/cogs/corebank.py`: Cap `log_queue` tối đa `500`, đảm bảo `_is_consuming = False` trong `finally:`, thêm timeout `10s–15s` cho các request HTTP ngoài (giữ nguyên hoàn toàn ledger CoreBank).
- `.github/workflows/keepalive.yml`: Lớp ping ngoài Render mỗi 10 phút (phút lẻ) qua GitHub Actions miễn phí trên repo Public.
- `scripts/keepalive-worker/`: Mẫu Cloudflare Worker dự phòng lớp 3 (kèm Discord Webhook alert).

### `TNC-Chatbot`
- Đồng bộ nâng cấp `bot/core/webserver.py`, `bot/main.py`, `bot/core/db.py`, và bổ sung `tests/test_reliability.py`.

## 3. Kết quả kiểm thử
- `python -m compileall -q bot`: **PASS (EXIT 0)** trên cả `Bot_Albion_TNC` và `TNC-Chatbot`.
- `Bot_Albion_TNC`: **12/12** test mới trong `bot/tests/test_reliability_anti_sleep.py` PASS; toàn bộ suite **138 passed, 0 failed** (1 test `gTTS` bị bỏ qua ở local do máy Windows cài `gTTS 2.2.4`, CI/Render dùng `gTTS>=2.5,<3`).
- `TNC-Chatbot`: **12/12 passed**.
