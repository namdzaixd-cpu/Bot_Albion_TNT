# Cloudflare Worker Keep-Alive (Lớp dự phòng thứ 3 — Tùy chọn)

Hệ thống đã có sẵn **2 lớp tự động**:
1. **Self-Ping mỗi 4 phút** bên trong `bot/core/webserver.py` (tự động chạy trên Render).
2. **GitHub Actions Cron mỗi 10 phút** (`.github/workflows/keepalive.yml`, miễn phí 100% trên repo Public).

Nếu muốn gắn thêm **lớp dự phòng thứ 3** độc lập hoàn toàn ngoài GitHub và có cảnh báo Discord Webhook khi sập:

1. Đăng nhập [Cloudflare Dashboard](https://dash.cloudflare.com/) (miễn phí, không cần thẻ) → **Workers & Pages** → **Create Worker**.
2. Dán toàn bộ nội dung [worker.js](./worker.js) và bấm **Deploy**.
3. Vào tab **Settings → Triggers → Cron Triggers** → thêm `*/5 * * * *`.
4. (Tùy chọn) Tab **Settings → Variables and Secrets**:
   - `BOT_URLS`: `https://bot-albion-tnc.onrender.com/health,https://<chatbot>.onrender.com/health`
   - `DISCORD_ALERT_WEBHOOK`: Webhook kênh báo lỗi Discord.
