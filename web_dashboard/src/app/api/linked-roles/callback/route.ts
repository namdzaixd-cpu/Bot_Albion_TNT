import { NextRequest, NextResponse } from "next/server";
import { getSigningSecret, verifyToken } from "@/lib/activityAuth";
import { supabase } from "@/lib/supabaseServer";

const REGION_API_BASE: Record<string, string> = {
  Americas: "https://gameinfo.albiononline.com/api/gameinfo",
  Asia: "https://gameinfo-sgp.albiononline.com/api/gameinfo",
  Europe: "https://gameinfo-ams.albiononline.com/api/gameinfo",
};

function getPublicOrigin(req: NextRequest): string {
  const configured = (process.env.NEXTAUTH_URL || "").trim().replace(/\/+$/, "");
  if (configured) return configured;
  return req.nextUrl.origin;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderHtmlPage(title: string, badge: string, bodyHtml: string, ok = true): NextResponse {
  const accent = ok ? "#67e8f9" : "#f87171";
  const html = `<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>${escapeHtml(title)}</title>
  <style>
    body { margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center; background:#05060f; color:#eef1ff; font-family:system-ui,-apple-system,sans-serif; padding:20px; }
    .card { max-width:480px; width:100%; background:#0d1024; border:1px solid #232a4d; border-radius:16px; padding:28px; box-shadow:0 20px 60px rgba(0,0,0,.6); }
    .badge { display:inline-block; font-size:12px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:${accent}; border:1px solid ${accent}44; background:${accent}14; padding:4px 10px; border-radius:999px; margin-bottom:14px; }
    h1 { margin:0 0 10px; font-size:22px; }
    p { margin:0 0 12px; color:#a5accf; line-height:1.55; font-size:14px; }
    .grid { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:16px 0; }
    .stat { background:#141833; border:1px solid #232a4d; border-radius:10px; padding:10px 12px; }
    .stat small { display:block; color:#8b90b8; font-size:11px; margin-bottom:3px; }
    .stat strong { font-size:15px; color:#fbbf77; }
    .tip { margin-top:14px; padding:12px; border-radius:10px; background:#0a0e26; border:1px dashed #2e3866; font-size:13px; color:#cdd5ff; }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">${escapeHtml(badge)}</div>
    <h1>${escapeHtml(title)}</h1>
    ${bodyHtml}
  </div>
</body>
</html>`;
  return new NextResponse(html, {
    status: ok ? 200 : 400,
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
  });
}

async function fetchAlbionPvpFameMillions(region: string, playerId: string): Promise<number> {
  const base = REGION_API_BASE[region] || REGION_API_BASE.Asia;
  try {
    const res = await fetch(`${base}/players/${encodeURIComponent(playerId)}`, {
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) return 0;
    const data = (await res.json()) as { KillFame?: number };
    const killFame = Number(data?.KillFame || 0);
    return Math.max(0, Math.floor(killFame / 1_000_000));
  } catch {
    return 0;
  }
}

export async function GET(req: NextRequest) {
  const clientId =
    process.env.LAB_DISCORD_CLIENT_ID ||
    process.env.NEXT_PUBLIC_LAB_DISCORD_CLIENT_ID ||
    process.env.DISCORD_CLIENT_ID ||
    process.env.NEXT_PUBLIC_DISCORD_CLIENT_ID ||
    "";
  const clientSecret =
    process.env.LAB_DISCORD_CLIENT_SECRET ||
    process.env.DISCORD_CLIENT_SECRET ||
    "";
  const signingSecret = getSigningSecret();

  if (!clientId || !clientSecret || !signingSecret) {
    return renderHtmlPage(
      "Chưa cấu hình Linked Roles",
      "Configuration Error",
      "<p>Thiếu biến môi trường DISCORD_CLIENT_ID / DISCORD_CLIENT_SECRET / NEXTAUTH_SECRET trên server.</p>",
      false
    );
  }

  const code = req.nextUrl.searchParams.get("code") || "";
  const state = req.nextUrl.searchParams.get("state") || "";
  const cookieState = req.cookies.get("tnc_lr_state")?.value || "";

  if (!code || !state || state !== cookieState) {
    return renderHtmlPage(
      "Phiên xác thực đã hết hạn",
      "Invalid State",
      "<p>Vui lòng quay lại kênh #lab-linked-roles trên Discord và bấm lại nút kết nối huy hiệu.</p>",
      false
    );
  }

  const verifiedState = verifyToken(state, signingSecret, "linked_roles_state");
  if (!verifiedState) {
    return renderHtmlPage(
      "Chữ ký OAuth2 không hợp lệ",
      "Expired",
      "<p>Liên kết đã hết hạn sau 5 phút. Vui lòng thử lại từ Discord.</p>",
      false
    );
  }

  try {
    const origin = getPublicOrigin(req);
    const redirectUri = `${origin}/api/linked-roles/callback`;

    const tokenRes = await fetch("https://discord.com/api/v10/oauth2/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        client_id: clientId,
        client_secret: clientSecret,
        grant_type: "authorization_code",
        code,
        redirect_uri: redirectUri,
      }),
      signal: AbortSignal.timeout(8000),
    });

    if (!tokenRes.ok) {
      return renderHtmlPage(
        "Không thể đổi mã Discord OAuth2",
        "OAuth Failed",
        "<p>Kiểm tra lại Redirect URL trong Discord Developer Portal đã khớp <code>/api/linked-roles/callback</code> chưa.</p>",
        false
      );
    }

    const tokenData = (await tokenRes.json()) as { access_token?: string };
    const accessToken = tokenData.access_token;
    if (!accessToken) {
      return renderHtmlPage("Thiếu Access Token", "OAuth Failed", "<p>Discord không trả về token hợp lệ.</p>", false);
    }

    const userRes = await fetch("https://discord.com/api/v10/users/@me", {
      headers: { Authorization: `Bearer ${accessToken}` },
      signal: AbortSignal.timeout(6000),
    });
    if (!userRes.ok) {
      return renderHtmlPage("Không lấy được tài khoản Discord", "Auth Error", "<p>Vui lòng thử lại sau ít phút.</p>", false);
    }

    const discordUser = (await userRes.json()) as {
      id: string;
      username: string;
      global_name?: string | null;
    };

    // Chỉ đọc (READ-ONLY) từ member_registry & user_economy hiện có
    const { data: registry } = await supabase
      .from("member_registry")
      .select("ign, player_id, region")
      .eq("discord_id", discordUser.id)
      .maybeSingle();

    let siphonedPoints = 0;
    const candidateKeys = [discordUser.id];
    if (registry?.ign) candidateKeys.push(registry.ign);
    const { data: spRows } = await supabase
      .from("user_economy")
      .select("user_id, silver_pieces")
      .in("user_id", candidateKeys);

    if (Array.isArray(spRows) && spRows.length > 0) {
      siphonedPoints = Math.max(
        0,
        ...spRows.map((r: { silver_pieces?: number }) => Number(r.silver_pieces || 0))
      );
    }

    const verifiedTnc = Boolean(registry?.ign && registry?.player_id);
    const pvpFameM =
      verifiedTnc && registry?.player_id
        ? await fetchAlbionPvpFameMillions(registry.region || "Asia", registry.player_id)
        : 0;
    const isCoreReady = verifiedTnc && (siphonedPoints >= 50 || pvpFameM >= 10);

    const pushRes = await fetch(
      `https://discord.com/api/v10/users/@me/applications/${encodeURIComponent(clientId)}/role-connections`,
      {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${accessToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          platform_name: "TNC Albion Passport",
          platform_username: registry?.ign || discordUser.global_name || discordUser.username,
          metadata: {
            verified_tnc: verifiedTnc ? 1 : 0,
            siphoned_points: siphonedPoints,
            pvp_fame_m: pvpFameM,
            is_core_ready: isCoreReady ? 1 : 0,
          },
        }),
        signal: AbortSignal.timeout(8000),
      }
    );

    if (!pushRes.ok) {
      const errText = await pushRes.text().catch(() => "");
      console.error("[linked-roles/callback] Push metadata failed:", pushRes.status, errText.slice(0, 200));
      return renderHtmlPage(
        "Chưa đăng ký Metadata Schema",
        "Metadata Missing",
        "<p>Hãy quay lại kênh #lab-linked-roles và bấm nút <b>Đăng ký Schema Metadata (1 lần)</b> bằng quyền Officer trước, rồi thử lại!</p>",
        false
      );
    }

    const res = renderHtmlPage(
      "Đồng bộ Huy Hiệu TNC thành công!",
      "TNC Albion Passport",
      `
      <p>Hồ sơ của <strong>${escapeHtml(registry?.ign || discordUser.username)}</strong> đã được đẩy lên hệ thống Linked Roles của Discord.</p>
      <div class="grid">
        <div class="stat"><small>Trạng thái TNC</small><strong>${verifiedTnc ? "Đã xác thực IGN" : "Chưa /registertnc"}</strong></div>
        <div class="stat"><small>Siphoned Points</small><strong>${siphonedPoints.toLocaleString("en-US")} SP</strong></div>
        <div class="stat"><small>PvP Fame</small><strong>${pvpFameM}M Fame</strong></div>
        <div class="stat"><small>Core TNC</small><strong>${isCoreReady ? "Đạt chuẩn" : "Đang tích lũy"}</strong></div>
      </div>
      <div class="tip">
        📌 Mở lại <strong>Discord → Bấm tên Server TNC → Linked Roles</strong> để nhận huy hiệu xác thực hiển thị ngay trên Profile của bạn!
      </div>`,
      true
    );
    res.cookies.delete("tnc_lr_state");
    return res;
  } catch (err) {
    console.error("[linked-roles/callback] Unexpected error:", err);
    return renderHtmlPage(
      "Lỗi đồng bộ huy hiệu",
      "Server Error",
      "<p>Đã xảy ra lỗi ngoài ý muốn khi liên hệ Discord/Supabase. Vui lòng thử lại sau.</p>",
      false
    );
  }
}
