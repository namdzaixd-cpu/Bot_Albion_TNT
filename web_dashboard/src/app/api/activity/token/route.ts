import { NextRequest, NextResponse } from "next/server";
import { getSigningSecret, isAdminDiscordId, signToken } from "@/lib/activityAuth";
import { GUILD_ID } from "@/lib/guild";

interface DiscordUser {
  id: string;
  username: string;
  global_name?: string | null;
  avatar?: string | null;
}

interface DiscordGuild {
  id: string;
  owner?: boolean;
  permissions?: string;
}

function buildAvatarUrl(user: DiscordUser): string | null {
  if (!user.avatar) return null;
  return `https://cdn.discordapp.com/avatars/${user.id}/${user.avatar}.png?size=128`;
}

export async function POST(req: NextRequest) {
  try {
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
      return NextResponse.json(
        { error: "Thiếu cấu hình LAB_DISCORD_CLIENT_ID / LAB_DISCORD_CLIENT_SECRET / NEXTAUTH_SECRET." },
        { status: 503 }
      );
    }

    const body = (await req.json().catch(() => null)) as { code?: unknown } | null;
    const code = typeof body?.code === "string" ? body.code.trim() : "";
    if (!code) {
      return NextResponse.json({ error: "Thiếu authorization code." }, { status: 400 });
    }

    const tokenRes = await fetch("https://discord.com/api/v10/oauth2/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        client_id: clientId,
        client_secret: clientSecret,
        grant_type: "authorization_code",
        code,
      }),
      signal: AbortSignal.timeout(8000),
    });

    if (!tokenRes.ok) {
      const detail = await tokenRes.text().catch(() => "");
      console.error("[activity/token] Discord token exchange failed:", tokenRes.status, detail.slice(0, 200));
      return NextResponse.json(
        { error: "Không thể xác thực Discord Activity OAuth2." },
        { status: 401 }
      );
    }

    const tokenData = (await tokenRes.json()) as { access_token?: string };
    const accessToken = tokenData.access_token;
    if (!accessToken) {
      return NextResponse.json({ error: "Discord không trả về access_token." }, { status: 401 });
    }

    const authHeaders = { Authorization: `Bearer ${accessToken}` };
    const [userRes, guildsRes] = await Promise.all([
      fetch("https://discord.com/api/v10/users/@me", {
        headers: authHeaders,
        signal: AbortSignal.timeout(6000),
      }),
      fetch("https://discord.com/api/v10/users/@me/guilds", {
        headers: authHeaders,
        signal: AbortSignal.timeout(6000),
      }),
    ]);

    if (!userRes.ok) {
      return NextResponse.json({ error: "Không thể lấy hồ sơ Discord." }, { status: 401 });
    }

    const discordUser = (await userRes.json()) as DiscordUser;
    const guilds = guildsRes.ok ? ((await guildsRes.json()) as DiscordGuild[]) : [];
    const targetGuild = guilds.find((g) => g.id === GUILD_ID);
    const isAdmin = isAdminDiscordId(discordUser.id);

    if (!targetGuild && !isAdmin) {
      return NextResponse.json(
        { error: "Chỉ thành viên Guild TNC mới được truy cập TNC Mini-App." },
        { status: 403 }
      );
    }

    let hasDiscordAdmin = false;
    if (targetGuild) {
      try {
        hasDiscordAdmin =
          Boolean(targetGuild.owner) ||
          (BigInt(targetGuild.permissions || "0") & BigInt(0x8)) !== BigInt(0);
      } catch {
        hasDiscordAdmin = false;
      }
    }

    const isOfficer = isAdmin || hasDiscordAdmin;
    const displayName = discordUser.global_name || discordUser.username;
    const avatarUrl = buildAvatarUrl(discordUser);

    const sessionToken = signToken(
      {
        sub: discordUser.id,
        username: displayName,
        avatar: avatarUrl,
        isOfficer,
        scope: "activity",
      },
      signingSecret,
      6 * 3600
    );

    return NextResponse.json({
      access_token: accessToken,
      session_token: sessionToken,
      user: {
        discordId: discordUser.id,
        username: displayName,
        avatar: avatarUrl,
        isOfficer,
      },
    });
  } catch (err) {
    console.error("[activity/token] Unexpected error:", err);
    return NextResponse.json({ error: "Lỗi máy chủ khi xác thực Activity." }, { status: 500 });
  }
}
