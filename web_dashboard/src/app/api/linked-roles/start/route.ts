import crypto from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { getSigningSecret, signToken } from "@/lib/activityAuth";

function getPublicOrigin(req: NextRequest): string {
  const configured = (process.env.NEXTAUTH_URL || "").trim().replace(/\/+$/, "");
  if (configured) return configured;
  return req.nextUrl.origin;
}

export async function GET(req: NextRequest) {
  const clientId =
    process.env.LAB_DISCORD_CLIENT_ID ||
    process.env.NEXT_PUBLIC_LAB_DISCORD_CLIENT_ID ||
    process.env.DISCORD_CLIENT_ID ||
    process.env.NEXT_PUBLIC_DISCORD_CLIENT_ID ||
    "";
  const signingSecret = getSigningSecret();

  if (!clientId || !signingSecret) {
    return NextResponse.json(
      { error: "Thiếu cấu hình LAB_DISCORD_CLIENT_ID hoặc NEXTAUTH_SECRET cho Linked Roles." },
      { status: 503 }
    );
  }

  const origin = getPublicOrigin(req);
  const redirectUri = `${origin}/api/linked-roles/callback`;
  const nonce = crypto.randomBytes(16).toString("hex");
  const signedState = signToken(
    { sub: nonce, scope: "linked_roles_state" },
    signingSecret,
    300
  );

  const authUrl = new URL("https://discord.com/oauth2/authorize");
  authUrl.searchParams.set("client_id", clientId);
  authUrl.searchParams.set("redirect_uri", redirectUri);
  authUrl.searchParams.set("response_type", "code");
  authUrl.searchParams.set("scope", "identify role_connections.write");
  authUrl.searchParams.set("state", signedState);
  authUrl.searchParams.set("prompt", "consent");

  const res = NextResponse.redirect(authUrl.toString());
  res.cookies.set("tnc_lr_state", signedState, {
    httpOnly: true,
    sameSite: "lax",
    secure: origin.startsWith("https://"),
    maxAge: 300,
    path: "/api/linked-roles",
  });
  return res;
}
