import crypto from "node:crypto";

export interface SignedPayload {
  sub: string;
  username?: string;
  avatar?: string | null;
  isOfficer?: boolean;
  scope: "activity" | "linked_roles_state";
  iat: number;
  exp: number;
}

const ALBION_ITEM_ID_RE = /^T[4-8]_[A-Z0-9_]{2,64}(?:@[1-4])?$/;

function toBase64Url(input: Buffer | string): string {
  return Buffer.from(input)
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/g, "");
}

function fromBase64Url(input: string): Buffer {
  const padded = input.replace(/-/g, "+").replace(/_/g, "/");
  const mod = padded.length % 4;
  const normalized = mod === 0 ? padded : padded + "=".repeat(4 - mod);
  return Buffer.from(normalized, "base64");
}

export function signToken(
  payload: Omit<SignedPayload, "iat" | "exp">,
  secret: string,
  ttlSeconds = 3600,
  nowSec = Math.floor(Date.now() / 1000)
): string {
  if (!secret || secret.length < 8) {
    throw new Error("Signing secret chưa được cấu hình an toàn.");
  }
  const fullPayload: SignedPayload = {
    ...payload,
    iat: nowSec,
    exp: nowSec + ttlSeconds,
  };
  const encoded = toBase64Url(JSON.stringify(fullPayload));
  const sig = crypto.createHmac("sha256", secret).update(encoded).digest();
  return `${encoded}.${toBase64Url(sig)}`;
}

export function verifyToken(
  token: string | null | undefined,
  secret: string,
  expectedScope?: SignedPayload["scope"],
  nowSec = Math.floor(Date.now() / 1000)
): SignedPayload | null {
  if (!token || !secret) return null;
  const parts = token.split(".");
  if (parts.length !== 2) return null;
  const [encoded, suppliedSig] = parts;
  if (!encoded || !suppliedSig) return null;

  const expectedSig = toBase64Url(
    crypto.createHmac("sha256", secret).update(encoded).digest()
  );

  const a = Buffer.from(suppliedSig, "utf8");
  const b = Buffer.from(expectedSig, "utf8");
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) {
    return null;
  }

  try {
    const parsed = JSON.parse(fromBase64Url(encoded).toString("utf8")) as SignedPayload;
    if (!parsed || typeof parsed.sub !== "string" || typeof parsed.exp !== "number") {
      return null;
    }
    if (parsed.exp <= nowSec) return null;
    if (expectedScope && parsed.scope !== expectedScope) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function verifyBearerSecret(
  authHeader: string | null | undefined,
  expectedSecret: string | undefined
): boolean {
  if (!authHeader || !expectedSecret) return false;
  const expected = `Bearer ${expectedSecret}`;
  const a = Buffer.from(authHeader, "utf8");
  const b = Buffer.from(expected, "utf8");
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

export function isValidAlbionItemId(itemId: string): boolean {
  return ALBION_ITEM_ID_RE.test(itemId);
}

export function isAdminDiscordId(
  userId?: string | null,
  adminIdsCsv = process.env.ADMIN_DISCORD_IDS || ""
): boolean {
  if (!userId) return false;
  const admins = adminIdsCsv
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  return admins.length > 0 && admins.includes(userId);
}
