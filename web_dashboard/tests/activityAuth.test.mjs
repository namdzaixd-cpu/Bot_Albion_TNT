import test from "node:test";
import assert from "node:assert/strict";
import {
  isAdminDiscordId,
  isValidAlbionItemId,
  signToken,
  verifyBearerSecret,
  verifyToken,
} from "../src/lib/activityAuthCore.ts";
import {
  DEFAULT_WAR_ROOM_SLOTS,
  normalizeLabState,
} from "../src/lib/wowLabDefaults.ts";

test("signToken và verifyToken hoạt động đúng và chặn chữ ký giả", () => {
  const secret = "super-secret-key-for-unit-test-1234";
  const now = 1_700_000_000;
  const token = signToken(
    { sub: "123456789", username: "Kudo", isOfficer: true, scope: "activity" },
    secret,
    600,
    now
  );

  const ok = verifyToken(token, secret, "activity", now + 100);
  assert.ok(ok);
  assert.equal(ok.sub, "123456789");
  assert.equal(ok.isOfficer, true);

  // Hết hạn -> null
  assert.equal(verifyToken(token, secret, "activity", now + 601), null);
  // Sai scope -> null
  assert.equal(verifyToken(token, secret, "linked_roles_state", now + 100), null);
  // Sai secret -> null
  assert.equal(verifyToken(token, "wrong-secret-key-0000", "activity", now + 100), null);
  // Sửa payload -> null
  const tampered = `${token.slice(0, -4)}AAAA`;
  assert.equal(verifyToken(tampered, secret, "activity", now + 100), null);
});

test("verifyBearerSecret kiểm tra fail-closed", () => {
  assert.equal(verifyBearerSecret("Bearer my-secret", "my-secret"), true);
  assert.equal(verifyBearerSecret("Bearer wrong", "my-secret"), false);
  assert.equal(verifyBearerSecret("", "my-secret"), false);
  assert.equal(verifyBearerSecret("Bearer my-secret", ""), false);
  assert.equal(verifyBearerSecret(null, undefined), false);
});

test("isValidAlbionItemId chặn SSRF và path traversal", () => {
  assert.equal(isValidAlbionItemId("T8_2H_MACE_MORGANA@1"), true);
  assert.equal(isValidAlbionItemId("T6_MAIN_CURSEDSTAFF_AVALON"), true);
  assert.equal(isValidAlbionItemId("T4_BAG@4"), true);

  assert.equal(isValidAlbionItemId("../etc/passwd"), false);
  assert.equal(isValidAlbionItemId("T8_AXE?foo=bar"), false);
  assert.equal(isValidAlbionItemId("http://evil.com/x"), false);
  assert.equal(isValidAlbionItemId("T9_FAKE"), false);
  assert.equal(isValidAlbionItemId("T8_AXE@5"), false);
});

test("isAdminDiscordId fail-closed khi danh sách admin trống", () => {
  assert.equal(isAdminDiscordId("111", ""), false);
  assert.equal(isAdminDiscordId("111", "111, 222"), true);
  assert.equal(isAdminDiscordId("333", "111, 222"), false);
});

test("normalizeLabState luôn trả đủ 10 slot chuẩn và bảo toàn người đã đăng ký", () => {
  const normalized = normalizeLabState({
    category_id: "999",
    war_room: {
      title: "Custom Test",
      updated_at: "2026-12-05T00:00:00Z",
      slots: [
        {
          slotId: "p1-tank-1",
          assigneeId: "u1",
          assigneeName: "Tanker",
          assigneeAvatar: null,
          claimedAt: "2026-12-05T00:00:00Z",
        },
      ],
    },
  });

  assert.equal(normalized.category_id, "999");
  assert.equal(normalized.war_room.slots.length, DEFAULT_WAR_ROOM_SLOTS.length);
  const first = normalized.war_room.slots.find((s) => s.slotId === "p1-tank-1");
  assert.equal(first?.assigneeId, "u1");
  assert.equal(first?.assigneeName, "Tanker");
});
