/**
 * Cloudflare Worker Cron Trigger — Keep-Alive lớp dự phòng độc lập cho Render.
 * Deploy miễn phí (100.000 request/ngày), gắn Cron Trigger: */5 * * * *
 *
 * Biến môi trường (Settings → Variables and Secrets trên Cloudflare):
 * - BOT_URLS: danh sách URL /health cách nhau bằng dấu phẩy
 *   (mặc định: https://bot-albion-tnc.onrender.com/health)
 * - DISCORD_ALERT_WEBHOOK (tùy chọn): Webhook kênh kỹ thuật báo khi bot lỗi HTTP
 */
export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(runKeepAlive(env));
  },

  async fetch(_request, env) {
    const results = await runKeepAlive(env);
    return new Response(JSON.stringify({ ok: true, results }, null, 2), {
      headers: { "content-type": "application/json; charset=utf-8" },
    });
  },
};

async function runKeepAlive(env) {
  const rawUrls = (env.BOT_URLS || "https://bot-albion-tnc.onrender.com/health")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  const results = [];
  for (const url of rawUrls) {
    const started = Date.now();
    try {
      const res = await fetch(url, {
        method: "GET",
        headers: { "User-Agent": "TNC-Cloudflare-KeepAlive/1.0" },
        signal: AbortSignal.timeout(25000),
      });
      const elapsed = Date.now() - started;
      let ready = null;
      try {
        const json = await res.json();
        ready = json?.ready ?? null;
      } catch {}
      results.push({ url, status: res.status, ready, elapsed_ms: elapsed });
      if (!res.ok) {
        await notifyDiscord(env, `⚠️ Keep-Alive lỗi HTTP ${res.status} tại ${url}`);
      }
    } catch (err) {
      const elapsed = Date.now() - started;
      const message = err instanceof Error ? err.message : String(err);
      results.push({ url, error: message, elapsed_ms: elapsed });
      await notifyDiscord(env, `🚨 Keep-Alive KHÔNG kết nối được ${url}: ${message}`);
    }
  }
  return results;
}

async function notifyDiscord(env, content) {
  const webhook = (env.DISCORD_ALERT_WEBHOOK || "").trim();
  if (!webhook) return;
  try {
    await fetch(webhook, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ content }),
      signal: AbortSignal.timeout(8000),
    });
  } catch {}
}
