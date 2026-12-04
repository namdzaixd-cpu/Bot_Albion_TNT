import type { NextRequest } from "next/server";
import { getToken } from "next-auth/jwt";
import {
  isAdminDiscordId,
  signToken,
  verifyBearerSecret,
  verifyToken,
} from "./activityAuthCore";

export { isAdminDiscordId, signToken, verifyBearerSecret, verifyToken };
export { isValidAlbionItemId } from "./activityAuthCore";

export interface ActivitySessionUser {
  discordId: string;
  username: string;
  avatar: string | null;
  isOfficer: boolean;
  source: "activity_token" | "nextauth";
}

export function getSigningSecret(): string {
  return process.env.NEXTAUTH_SECRET || process.env.WEBHOOK_SECRET || "";
}

export async function authenticateActivityRequest(
  req: NextRequest
): Promise<ActivitySessionUser | null> {
  const secret = getSigningSecret();
  const authHeader = req.headers.get("authorization") || "";

  if (authHeader.startsWith("Bearer ") && secret) {
    const rawToken = authHeader.slice(7).trim();
    const verified = verifyToken(rawToken, secret, "activity");
    if (verified) {
      return {
        discordId: verified.sub,
        username: verified.username || "TNC Member",
        avatar: verified.avatar ?? null,
        isOfficer: Boolean(verified.isOfficer) || isAdminDiscordId(verified.sub),
        source: "activity_token",
      };
    }
  }

  // Fallback an toàn cho Admin/Officer mở preview /activity trên trình duyệt thường
  if (process.env.NEXTAUTH_SECRET) {
    const nextAuthToken = await getToken({
      req,
      secret: process.env.NEXTAUTH_SECRET,
    });
    if (nextAuthToken?.sub) {
      return {
        discordId: nextAuthToken.sub,
        username: String(nextAuthToken.name || "TNC Officer"),
        avatar: typeof nextAuthToken.picture === "string" ? nextAuthToken.picture : null,
        isOfficer: isAdminDiscordId(nextAuthToken.sub),
        source: "nextauth",
      };
    }
  }

  return null;
}
