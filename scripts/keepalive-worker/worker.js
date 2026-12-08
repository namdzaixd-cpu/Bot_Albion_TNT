// Cloudflare Worker Cron Trigger — Keep-Alive & Auto-Healer lớp dự phòng độc lập.
// Deploy miễn phí (100.000 request/ngày), gắn Cron Trigger: */5 * * * *
//
// Biến môi trường (Settings → Variables and Secrets trên Cloudflare):
// - BOT_URLS: danh sách URL /health cách nhau bằng dấu phẩy
//   (mặc định: https://bot-albion-tnc.onrender.com/health)
// - RENDER_DEPLOY_HOOK_URL (tùy chọn): Deploy Hook của Render để tự ép redeploy khi bot chết 2 nhịp liên tiếp
// - DISCORD_ALERT_WEBHOOK (tùy chọn): Webhook kênh kỹ thuật báo khi bot lỗi hoặc vừa tự hồi sinh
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

async function probeHealth(url) {
  const started = Date.now();
  try {
    const res = await fetch(url, {
      method: "GET",
      headers: { "User-Agent": "TNC-Cloudflare-AutoHealer/2.0" },
      signal: AbortSignal.timeout(25000),
    });
    const elapsed_ms = Date.now() - started;
    let json = null;
    try {
      json = await res.json();
    } catch {}
    const uptime_s = Number(json?.uptime_s ?? 0);
    const healthy =
      res.ok &&
      (json == null || json.healthy === true || uptime_s < 120);
    return { url, status: res.status, healthy, json, elapsed_ms, error: null };
  } catch (err) {
    return {
      url,
      status: 0,
      healthy: false,
      json: null,
      elapsed_ms: Date.now() - started,
      error: err instanceof Error ? err.message : String(err),
    };
  }
}

async function runKeepAlive(env) {
  const rawUrls = (env.BOT_URLS || "https://bot-albion-tnc.onrender.com/health")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  const results = [];
  for (const url of rawUrls) {
    let check = await probeHealth(url);
    if (!check.healthy) {
      await new Promise((r) => setTimeout(r, 15000));
      check = await probeHealth(url);
    }
    results.push({
      url,
      status: check.status,
      healthy: check.healthy,
      ready: check.json?.ready ?? null,
      rx_age_s: check.json?.rx_age_s ?? null,
      elapsed_ms: check.elapsed_ms,
      error: check.error,
    });

    if (!check.healthy) {
      const reason = check.error || `HTTP ${check.status}, ready=${check.json?.ready}, rx_age=${check.json?.rx_age_s}s`;
      const hook = (env.RENDER_DEPLOY_HOOK_URL || "").trim();
      const nowMin = new Date().getUTCMinutes();
      if (hook && nowMin % 20 < 5) {
        try {
          await fetch(hook, { method: "POST", signal: AbortSignal.timeout(15000) });
          await notifyDiscord(env, `🚑 **[Cloudflare Auto-Heal]** ${url} lỗi (${reason}) → đã tự kích Render Deploy Hook.`);
        } catch (e) {
          await notifyDiscord(env, `🚨 **[Cloudflare Auto-Heal]** ${url} lỗi (${reason}) và gọi Deploy Hook thất bại: ${e}`);
        }
      } else {
        await notifyDiscord(env, `⚠️ **[Cloudflare Keep-Alive]** ${url} bất thường: ${reason}`);
      }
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
