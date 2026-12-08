# Cloudflare Worker Keep-Alive & Auto-Healer (Lớp dự phòng độc lập — Tùy chọn)

Hệ thống đã có sẵn **2 lớp hoàn toàn tự động**:
1. **Trong bot:** Self-Ping 4 phút + OS-thread Watchdog 3 tầng (Soft Heal 180s → Hard Restart 300s) + Smart Slash Sync + Stale Button Recovery.
2. **GitHub Actions:** `.github/workflows/keepalive.yml` (ping & Auto-Heal qua `RENDER_DEPLOY_HOOK_URL` mỗi 10 phút) + `.github/workflows/keep-actions-active.yml` (giữ cron sống mãi không bị GitHub tắt sau 60 ngày).

Nếu muốn gắn thêm **lớp dự phòng độc lập trên Cloudflare Edge** (miễn phí 100.000 request/ngày):

1. Đăng nhập [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages** → **Create Worker**.
2. Dán toàn bộ nội dung [worker.js](./worker.js) và bấm **Deploy**.
3. Vào **Settings → Triggers → Cron Triggers** → thêm `*/5 * * * *`.
4. (Tùy chọn) Tab **Settings → Variables and Secrets**:
   - `BOT_URLS`: `https://bot-albion-tnc.onrender.com/health,https://<chatbot>.onrender.com/health`
   - `RENDER_DEPLOY_HOOK_URL`: Render Deploy Hook để tự ép redeploy nếu bot chết 2 nhịp liên tiếp (tự giới hạn cooldown 20 phút).
   - `DISCORD_ALERT_WEBHOOK`: Webhook kênh báo lỗi Discord.
