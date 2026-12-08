# Implementation Plan: Kiến Trúc Zero-Touch Self-Healing Toàn Diện (Phương án B)

> **Mục tiêu:** Biến `Bot_Albion_TNC` (và đồng bộ lõi sang `TNC-Chatbot`) thành hệ thống **tự phát hiện – tự chữa lành khép kín 24/7** từ bên trong lẫn bên ngoài với chi phí **\$0**, loại bỏ tối đa việc người dùng phải bận tâm hay thao tác thủ công.

---

## 1. Tổng quan kiến trúc tự phục hồi (4 lớp khép kín)

```mermaid
flowchart TD
    A["Discord Gateway & Người dùng"] --> B["Lớp 1: Trong Bot (Stale Interaction + Smart Sync)"]
    B --> C["Lớp 2: OS-Thread Watchdog 3 tầng<br/>(Event Loop + Gateway State + KeepAlive _last_recv/_last_ack)"]
    C -->|"Nấc 1 (180s): Soft Heal"| D["Đóng & nối lại WebSocket (code 4000)<br/>Không restart container, không mất cache"]
    C -->|"Nấc 2 (300s) hoặc treo Loop"| E["SIGTERM + Fallback os._exit(1)<br/>Render tự khởi động lại sạch"]
    F["Lớp 3: /health JSON chi tiết<br/>(healthy, ready, rx_age_s, loop_lag_s, uptime_s)"] --> G["Lớp 4: External Auto-Healer<br/>(GitHub Actions 10 phút + Auto-Keep-Active 1 lần/tháng)"]
    G -->|"Lỗi HTTP hoặc healthy=false 2 lần liên tiếp"| H["Tự gọi RENDER_DEPLOY_HOOK_URL (cooldown 20p)<br/>+ Cảnh báo DISCORD_ALERT_WEBHOOK (tùy chọn)"]
```

---

## 2. Chi tiết thay đổi theo từng file

### A. `Bot_Albion_TNC` (Bot chính)

#### 1. `bot/main.py` — Watchdog 3 tầng, Phục hồi 2 nấc, Smart Slash Sync & Stale Interaction Recovery
- **Đo nhịp WebSocket thực (`_get_socket_rx_age`):**
  - Đọc trực tiếp `bot.ws._keep_alive._last_recv` và `_last_ack` (`time.perf_counter()` có sẵn trong `discord.py 2.7.1`) — **0 chi phí CPU/RAM**, không cần bật `enable_debug_events=True`.
  - Lưu `bot._health_metrics = {"loop_lag_s": ..., "rx_age_s": ..., "healthy": ..., "soft_heals": ...}` để `/health` đọc nhanh không cần lock nặng.
- **Tự phục hồi 2 nấc trong `_gateway_watchdog_loop`:**
  - **Nấc 1 — Soft Heal (khi gateway mất kết nối hoặc `rx_age_s >= 180s`):**
    - Nếu event loop vẫn phản hồi bình thường và chưa thử Soft Heal trong chu kỳ lỗi hiện tại: gọi `asyncio.run_coroutine_threadsafe(ws.close(code=4000), bot.loop)` để `discord.py` tự mở phiên WebSocket mới sạch mà **không restart container, không mất cache RAM, không chạy lại `tree.sync`**.
    - Ghi log rõ ràng `🩺 [Watchdog] Thử Soft Heal (đóng & nối lại WebSocket)...`.
  - **Nấc 2 — Hard Restart (khi Event Loop treo `>= 180s` HOẶC Gateway vẫn chết sau Soft Heal tới `>= 300s`):**
    - Gọi `_trigger_restart(...)` (`SIGTERM` + fallback `os._exit(1)` sau 10s) để Render khởi động lại container mới.
- **Smart Slash Command Sync (`_sync_commands_if_needed` trong `setup_hook`):**
  - Tạo SHA-256 hash từ chữ ký toàn bộ lệnh (`[cmd.to_dict(self.tree) for cmd in self.tree.get_commands(guild=guild)]`).
  - Đối chiếu với bản lưu `tnc_command_sync_v1.json` trên Supabase (`json_storage`):
    - Nếu trùng hash và không bật `FORCE_COMMAND_SYNC=1` → **bỏ qua `tree.sync()`**, bot sẵn sàng nhận lệnh chỉ sau ~3 giây và tránh tuyệt đối rate-limit `429` khi restart.
    - Nếu khác hash (vừa thêm/sửa lệnh) hoặc đọc DB thất bại → chạy `tree.sync(guild=guild)` và lưu lại hash mới.
- **Stale Interaction Auto-Recovery (`@bot.event async def on_interaction`):**
  - Chỉ theo dõi `interaction.type == discord.InteractionType.component` (`Button` / `Select`).
  - Lên lịch tác vụ nền cực nhẹ ngủ `1.8s`; nếu sau `1.8s` `not interaction.response.is_done()` (nghĩa là nút/menu cũ không còn View nào lắng nghe sau restart hoặc đã hết hạn `timeout`) → tự động gửi 1 thông báo ephemeral:
    > *"⏳ Nút/bảng tương tác này đã hết hạn hoặc cũ sau lần cập nhật bot. Vui lòng dùng bảng mới nhất hoặc gọi lại lệnh tương ứng."*
  - Bắt `discord.HTTPException` / `discord.NotFound` an toàn (không ảnh hưởng bất kỳ View hợp lệ nào đang `defer()` hoặc `send_modal()` trong < 1.8s).

#### 2. `bot/core/webserver.py` — Mở rộng `/health` phục vụ External Auto-Healer
- Bổ sung vào JSON trả về của `GET/HEAD /health`:
  - `healthy`: `bool` (`ready == True` và `loop_lag_s < 60` và `(rx_age_s is None or rx_age_s < 180)`).
  - `rx_age_s`: số giây kể từ lần cuối nhận gói WebSocket / `HEARTBEAT_ACK` từ Discord.
  - `loop_lag_s`: độ trễ thực tế của asyncio event loop.
  - `soft_heals`: số lần tự phục hồi mềm trong phiên hiện tại.
- Vẫn trả `HTTP 200` (để Render/UptimeRobot không bị lỗi deploy lúc cold start); External Auto-Healer sẽ đọc trực tiếp trường `healthy` và `uptime_s`.

#### 3. `.github/workflows/keepalive.yml` — Nâng cấp thành External Auto-Healer
- Giữ lịch cron phút lẻ mỗi 10 phút (`2,12,22,32,42,52 * * * *`) + `workflow_dispatch`.
- Quy trình kiểm tra & tự fix thông minh:
  1. Gọi `GET /health` (timeout 35s) và phân tích JSON bằng `python3` có sẵn trên runner.
  2. Nếu `HTTP 200` và (`healthy == true` **hoặc** `uptime_s < 120`) → **Khỏe mạnh, kết thúc.**
  3. Nếu lỗi HTTP hoặc `healthy == false` (khi `uptime_s >= 120`):
     - Ngủ **25 giây** và kiểm tra lại **lần 2** (loại bỏ nhiễu mạng tạm thời).
     - Nếu lần 2 vẫn lỗi:
       - Tự động giới hạn **cooldown 20 phút** (chỉ kích Deploy Hook ở các nhịp phút `00–09`, `20–29`, `40–49`, hoặc khi chạy tay `workflow_dispatch`) để tránh bão redeploy khi Discord sập toàn cầu.
       - Nếu đã cấu hình Secret `RENDER_DEPLOY_HOOK_URL`: gửi `POST` kích Render dựng lại container sạch.
       - Nếu chưa cấu hình `RENDER_DEPLOY_HOOK_URL`: ghi log cảnh báo rõ ràng (không làm fail ảo pipeline nếu không muốn spam email).
       - Nếu có Secret `DISCORD_ALERT_WEBHOOK`: gửi 1 dòng cảnh báo ngắn vào kênh kỹ thuật Discord.

#### 4. `.github/workflows/keep-actions-active.yml` — Chống GitHub tắt cron sau 60 ngày
- Chạy **1 lần mỗi tháng** (`0 3 1 * *`, ngày mùng 1 lúc 03:00 UTC) + `workflow_dispatch`.
- Dùng sẵn `GITHUB_TOKEN` (`permissions: contents: write`) cập nhật 1 dòng timestamp vào `.github/keepalive-pulse` và commit với `[skip ci]` → đảm bảo repo **không bao giờ chạm mốc 60 ngày không hoạt động** mà GitHub tắt cron, hoàn toàn **0 thao tác thủ công**.

#### 5. `scripts/keepalive-worker/worker.js` & `README.md`
- Cập nhật đồng bộ logic đọc `healthy`, `rx_age_s`, kiểm tra 2 lần và hỗ trợ tùy chọn `RENDER_DEPLOY_HOOK_URL` cho người dùng nếu sau này muốn thêm lớp Cloudflare Worker.

---

### B. `TNC-Chatbot` (Đồng bộ phần lõi tự phục hồi)
- `TNC-Chatbot/bot/main.py`: Thêm đo `ws._keep_alive._last_recv/_last_ack`, phục hồi 2 nấc (Soft Heal 180s → Hard Restart 300s), Smart Slash Sync (`tnc_chatbot_command_sync_v1.json`), và Stale Component Fallback.
- `TNC-Chatbot/bot/core/webserver.py`: Mở rộng `/health` trả thêm `healthy`, `rx_age_s`, `loop_lag_s`, `soft_heals`.

---

### C. Kiểm thử, Tài liệu & Phạm vi bảo vệ
- **Không đụng:** `bot/cogs/siphoned.py`, `bot/cogs/werewolf.py`, `bot/tests/test_werewolf_logic.py`, `JOY`, `JS-Albion-Online-Scan`, và các logic nghiệp vụ hiện có.
- **Unit tests bổ sung:**
  - `Bot_Albion_TNC/bot/tests/test_reliability_anti_sleep.py`: test `_get_socket_rx_age`, Soft Heal → Hard Restart 2 nấc, Smart Slash Sync (bỏ qua khi trùng hash, sync lại khi đổi lệnh hoặc bật `FORCE_COMMAND_SYNC`), Stale Component Auto-Recovery (chỉ gửi fallback khi sau delay chưa `is_done()`), và `/health` trả đúng `healthy`/`rx_age_s`/`loop_lag_s`.
  - `TNC-Chatbot/tests/test_reliability.py`: test đồng bộ cho `TNC-Chatbot`.
- **Tài liệu:** Cập nhật `docs/features/bot_reliability_anti_sleep.md`, `docs/timeline.md`, và lưu trữ bản sao artifacts vào `docs/tasks/2026-12-09_zero_touch_self_healing/`.

---

## 3. Tiêu chí kiểm chứng sau khi triển khai
1. `python -m compileall -q bot` pass (EXIT 0) trên cả `Bot_Albion_TNC` và `TNC-Chatbot`.
2. Toàn bộ `pytest` pass trên cả 2 repo (kèm tất cả test mới cho Self-Healing).
3. Push sạch (sau `git fetch`) lên `origin/main` và `origin/master`.
4. Xác minh trực tiếp trên production sau khi Render deploy:
   - `GET https://bot-albion-tnc.onrender.com/health` trả `HTTP 200` với đầy đủ `healthy: true`, `ready: true`, `rx_age_s` nhỏ (< 60s), `loop_lag_s` nhỏ (< 1s).
   - `system_logs` trên Supabase ghi nhận Smart Sync hoạt động và **0 lỗi**.
5. Hướng dẫn bạn đúng **1 thao tác tùy chọn 30 giây** dán `RENDER_DEPLOY_HOOK_URL` vào GitHub Secrets (nếu bạn muốn bật nốt tự động ép Render redeploy từ ngoài).
