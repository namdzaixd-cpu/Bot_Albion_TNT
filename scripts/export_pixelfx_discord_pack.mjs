#!/usr/bin/env node
/**
 * Xuất trọn bộ GIF động & Animated Emoji độc quyền từ pixelfx cho Bot_Albion_TNC.
 *
 * Đầu ra tại: Bot_Albion_TNC/image/pixelfx_pack/
 *   - emojis/      : 128x128 vuông, nền trong suốt, đảm bảo <= 256 KB (chuẩn Discord Animated Emoji)
 *   - thumbnails/  : 256x256 vuông, nền tối Discord Embed (#2b2d31) giúp additive glow rực rỡ
 *   - preview.html : Trang xem trước toàn bộ bộ pack trên trình duyệt
 *   - manifest.json: Danh mục metadata + dung lượng từng file
 *
 * Chạy: node scripts/export_pixelfx_discord_pack.mjs
 */
import { existsSync, mkdirSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const BOT_REPO_ROOT = resolve(__dirname, "..");
const PIXELFX_ROOT = resolve(BOT_REPO_ROOT, "..", "..", "pixelfx");
const OUT_ROOT = join(BOT_REPO_ROOT, "image", "pixelfx_pack");
const EMOJI_DIR = join(OUT_ROOT, "emojis");
const THUMB_DIR = join(OUT_ROOT, "thumbnails");

if (!existsSync(join(PIXELFX_ROOT, "tools", "lib", "fxlib.mjs"))) {
  console.error(`❌ Không tìm thấy pixelfx tại: ${PIXELFX_ROOT}`);
  process.exit(1);
}

const fxlib = await import(pathToFileURL(join(PIXELFX_ROOT, "tools", "lib", "fxlib.mjs")).href);
const core = await import(pathToFileURL(join(PIXELFX_ROOT, "src", "core", "index.js")).href);
const { encodePNG } = await import(pathToFileURL(join(PIXELFX_ROOT, "tools", "lib", "png.mjs")).href);

// ============================================================================
// BẢNG MÀU PHẨM CHẤT ALBION ONLINE (8 bậc tối -> sáng)
// ============================================================================
const ALBION_PALETTES = {
  green:  ["#071f10", "#114724", "#1d7a3c", "#2eb85c", "#52e37d", "#96f7b0", "#d4ffe0", "#ffffff"],
  blue:   ["#07162e", "#103266", "#1b58b0", "#2f86eb", "#5cb8ff", "#9cdbff", "#d6f2ff", "#ffffff"],
  purple: ["#1b0830", "#3d126b", "#6b22b5", "#9d46f0", "#c47aff", "#e0b3ff", "#f3dfff", "#ffffff"],
  gold:   ["#261404", "#593008", "#9c590c", "#d98f16", "#f7be2c", "#ffe066", "#fff4bf", "#ffffff"],
};

const RARITY_LABELS = {
  green:  "Xanh lá (Uncommon)",
  blue:   "Xanh dương (Rare)",
  purple: "Tím (Epic)",
  gold:   "Vàng (Legendary)",
};

// Nền tối chuẩn Discord Embed (#2b2d31) ở dạng RGBA uint32 little-endian (R | G<<8 | B<<16 | A<<24)
const DISCORD_EMBED_BG = (0x2b) | (0x2d << 8) | (0x31 << 16) | (0xff << 24);
const MAX_EMOJI_BYTES = 256 * 1024; // 256 KB giới hạn cứng Discord Animated Emoji

// ============================================================================
// DANH MỤC 24 HIỆU ỨNG CẦN XUẤT
// ============================================================================
const ITEMS = [
  // --- Nhóm 1: Objective Ping (/objping) — 4 loại x 4 màu phẩm chất Albion ---
  ...["green", "blue", "purple", "gold"].map((r) => ({
    name: `obj_chest_${r}`,
    group: "Objective Ping (/objping)",
    label: `Chest — ${RARITY_LABELS[r]}`,
    effect: "pickups/chest-open",
    options: { palette: ALBION_PALETTES[r] },
    actor: false,
  })),
  ...["green", "blue", "purple", "gold"].map((r) => ({
    name: `obj_node_${r}`,
    group: "Objective Ping (/objping)",
    label: `Crystal / Node — ${RARITY_LABELS[r]}`,
    effect: "pickups/crystal-shard",
    options: { palette: ALBION_PALETTES[r] },
    actor: false,
  })),
  ...["green", "blue", "purple", "gold"].map((r) => ({
    name: `obj_core_${r}`,
    group: "Objective Ping (/objping)",
    label: `Power Core — ${RARITY_LABELS[r]}`,
    effect: "scifi/energy-core",
    options: { palette: ALBION_PALETTES[r] },
    actor: false,
  })),
  ...["green", "blue", "purple", "gold"].map((r) => ({
    name: `obj_vortex_${r}`,
    group: "Objective Ping (/objping)",
    label: `Vortex / Portal — ${RARITY_LABELS[r]}`,
    effect: "arcane/portal",
    options: { palette: ALBION_PALETTES[r] },
    actor: false,
  })),

  // --- Nhóm 2: Core-Bank / SP Top / Duyệt đơn Onboarding ---
  {
    name: "tnc_achievement_gold",
    group: "Core-Bank / SP Top / Onboarding",
    label: "Thành tích / Top SP (Vàng)",
    effect: "ui/achievement",
    options: { palette: ALBION_PALETTES.gold },
    actor: false,
  },
  {
    name: "tnc_coin_collect_gold",
    group: "Core-Bank / SP Top / Onboarding",
    label: "Thu bạc / Core-Bank (Vàng)",
    effect: "ui/coin-collect",
    options: { palette: ALBION_PALETTES.gold },
    actor: false,
  },
  {
    name: "tnc_confetti",
    group: "Core-Bank / SP Top / Onboarding",
    label: "Pháo giấy chúc mừng / Duyệt đơn",
    effect: "ui/confetti",
    options: {},
    actor: false,
  },
  {
    name: "tnc_blessing_gold",
    group: "Core-Bank / SP Top / Onboarding",
    label: "Chúc phúc / Chào đón thành viên (Vàng)",
    effect: "holy/blessing",
    options: { palette: ALBION_PALETTES.gold },
    actor: false,
  },

  // --- Nhóm 3: Massing CTA / ZvZ Roles ---
  {
    name: "role_tank_cleave",
    group: "Massing CTA / ZvZ Roles",
    label: "Tank / Engage — Heavy Cleave",
    effect: "melee/heavy-cleave",
    options: {},
    actor: false,
  },
  {
    name: "role_healer_ring",
    group: "Massing CTA / ZvZ Roles",
    label: "Healer — Healing Ring",
    effect: "holy/heal-aoe",
    options: { palette: ALBION_PALETTES.green },
    actor: false,
  },
  {
    name: "role_support_frost",
    group: "Massing CTA / ZvZ Roles",
    label: "Support / CC — Frost Nova",
    effect: "ice/frost-nova",
    options: { palette: ALBION_PALETTES.blue },
    actor: false,
  },
  {
    name: "role_dps_fire",
    group: "Massing CTA / ZvZ Roles",
    label: "DPS — Fire Ring",
    effect: "fire/fire-ring",
    options: {},
    actor: false,
  },
];

// ============================================================================
// RENDER FRAME + TỰ CẮT KHUNG VUÔNG + SCALE SẮC NÉT + XUẤT GIF CHUẨN DISCORD
// ============================================================================

/** Render toàn bộ frame trong suốt (bg=null) và nền tối Discord (bg=DISCORD_EMBED_BG). */
function renderRawEffect(fx, { fps, options, actor }) {
  const { meta } = fx;
  const [w, h] = meta.size;
  const [ox, oy] = meta.origin;
  const targetFps = fps ?? meta.fps ?? 30;
  const n = Math.max(1, Math.round(meta.duration * targetFps) + (meta.loop ? 0 : 1));
  const frame = core.createFrame(w, h);
  const inst = core.createFx(fx.mod, { x: ox, y: oy, ...(options ?? {}) });
  const standIn = meta.actor && actor !== false ? inst.options.actor ?? core.stockActor() : null;

  const clearFrames = [];
  const darkFrames = [];
  for (let i = 0; i < n; i++) {
    if (i > 0) inst.update(1 / targetFps);
    core.clearFrame(frame);
    inst.draw(frame, "back");
    if (standIn) {
      const tCur = meta.loop ? inst.t % meta.duration : Math.min(inst.t, meta.duration);
      core.drawActor(
        core.painterFor(frame).place(ox, oy, false),
        standIn,
        core.actorAlphaOf(fx.mod, tCur, inst.options),
      );
    }
    inst.draw(frame, "front");
    fxlib.edgeFade(frame, 4);
    clearFrames.push(core.composite(frame, new Uint8ClampedArray(w * h * 4), null));
    darkFrames.push(core.composite(frame, new Uint8ClampedArray(w * h * 4), DISCORD_EMBED_BG));
  }
  return { w, h, fps: targetFps, n, clearFrames, darkFrames };
}

/** Tìm khung bao chung của toàn bộ pixel hiển thị (alpha >= 20) để căn giữa vuông gọn. */
function findContentBounds(clearFrames, w, h) {
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (const rgba of clearFrames) {
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        if (rgba[(y * w + x) * 4 + 3] >= 20) {
          if (x < x0) x0 = x;
          if (x > x1) x1 = x;
          if (y < y0) y0 = y;
          if (y > y1) y1 = y;
        }
      }
    }
  }
  if (x1 < x0 || y1 < y0) return { x0: 0, y0: 0, side: Math.max(w, h) };
  const pad = 2;
  const cw = x1 - x0 + 1 + pad * 2;
  const ch = y1 - y0 + 1 + pad * 2;
  const side = Math.max(cw, ch);
  const cx = Math.floor((x0 + x1 + 1) / 2);
  const cy = Math.floor((y0 + y1 + 1) / 2);
  return {
    x0: cx - Math.floor(side / 2),
    y0: cy - Math.floor(side / 2),
    side,
  };
}

/** Cắt vùng vuông từ ảnh nguồn, nền ngoài vùng cắt là fillRgba. */
function cropSquare(rgba, w, h, bounds, fillRgba) {
  const { x0, y0, side } = bounds;
  const out = new Uint8ClampedArray(side * side * 4);
  if (fillRgba[3] > 0) {
    for (let i = 0; i < side * side; i++) out.set(fillRgba, i * 4);
  }
  for (let dy = 0; dy < side; dy++) {
    const sy = y0 + dy;
    if (sy < 0 || sy >= h) continue;
    for (let dx = 0; dx < side; dx++) {
      const sx = x0 + dx;
      if (sx < 0 || sx >= w) continue;
      const si = (sy * w + sx) * 4;
      const di = (dy * side + dx) * 4;
      out[di] = rgba[si];
      out[di + 1] = rgba[si + 1];
      out[di + 2] = rgba[si + 2];
      out[di + 3] = rgba[si + 3];
    }
  }
  return out;
}

/** Giảm tần số frame đều tay khi cần nén nhẹ dung lượng. */
function sampleFrames(frames, srcFps, targetFps) {
  if (targetFps >= srcFps) return { frames, fps: srcFps };
  const step = srcFps / targetFps;
  const sampled = [];
  for (let pos = 0; pos < frames.length; pos += step) {
    sampled.push(frames[Math.min(frames.length - 1, Math.floor(pos))]);
  }
  return { frames: sampled, fps: targetFps };
}

/** Mã hóa GIF bằng ffmpeg giữ sắc nét pixel art (flags=neighbor). */
function encodeGif(outPath, squareFrames, side, fps, targetSize, { transparent, maxColors }) {
  const inputBuf = Buffer.concat(squareFrames.map((f) => Buffer.from(f.buffer)));
  const scaleFilter = `scale=${targetSize}:${targetSize}:flags=neighbor`;
  const vf = transparent
    ? `${scaleFilter},split[a][b];[a]palettegen=max_colors=${maxColors}:reserve_transparent=1:stats_mode=diff[p];[b][p]paletteuse=dither=none:alpha_threshold=48`
    : `${scaleFilter},split[a][b];[a]palettegen=max_colors=${maxColors}:stats_mode=full[p];[b][p]paletteuse=dither=none`;

  const args = [
    "-v", "error",
    "-y",
    "-f", "rawvideo",
    "-pix_fmt", "rgba",
    "-s", `${side}x${side}`,
    "-r", String(fps),
    "-i", "-",
    "-vf", vf,
    "-gifflags", "-offsetting",
    "-loop", "0",
    outPath,
  ];
  mkdirSync(dirname(outPath), { recursive: true });
  const res = spawnSync("ffmpeg", args, { input: inputBuf, maxBuffer: 1 << 30 });
  if (res.error) throw res.error;
  if (res.status !== 0) throw new Error(`ffmpeg failed: ${res.stderr.toString()}`);
  return statSync(outPath).size;
}

/** Xuất Animated Emoji <= 256 KB với tự động điều chỉnh nhẹ nếu vượt ngưỡng. */
function exportEmojiGif(outPath, squareClearFrames, side, srcFps) {
  const attempts = [
    { fps: 20, maxColors: 128 },
    { fps: 18, maxColors: 96 },
    { fps: 15, maxColors: 64 },
    { fps: 12, maxColors: 48 },
    { fps: 10, maxColors: 32 },
  ];
  let lastSize = 0;
  let used = attempts[0];
  for (const cfg of attempts) {
    const { frames, fps } = sampleFrames(squareClearFrames, srcFps, cfg.fps);
    lastSize = encodeGif(outPath, frames, side, fps, 128, {
      transparent: true,
      maxColors: cfg.maxColors,
    });
    used = { fps, maxColors: cfg.maxColors };
    if (lastSize <= MAX_EMOJI_BYTES) break;
  }
  return { bytes: lastSize, ...used };
}

/** Tạo ảnh bảng tổng hợp PNG (6 cột x 4 hàng) để kiểm tra trực quan chất lượng toàn bộ 24 hiệu ứng. */
function buildVisualContactSheet(snapshots) {
  const cols = 6, rows = Math.ceil(snapshots.length / cols);
  const cell = 128, pad = 12, labelH = 18, headerH = 36;
  const W = pad + cols * (cell + pad);
  const H = headerH + rows * (cell + labelH + pad) + pad;
  const img = fxlib.canvas(W, H, [24, 25, 29, 255]);
  img.text("TNC PIXELFX DISCORD PACK - 24 EFFECTS (ALBION PALETTES)", pad, 10, 2, [255, 224, 102]);

  snapshots.forEach((snap, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    const x = pad + col * (cell + pad);
    const y = headerH + row * (cell + labelH + pad);
    img.text(snap.shortLabel, x, y, 1, [220, 222, 232]);
    // Scale nearest-neighbor từ side -> cell
    const scaled = new Uint8ClampedArray(cell * cell * 4);
    for (let dy = 0; dy < cell; dy++) {
      const sy = Math.floor((dy * snap.side) / cell);
      for (let dx = 0; dx < cell; dx++) {
        const sx = Math.floor((dx * snap.side) / cell);
        const si = (sy * snap.side + sx) * 4;
        const di = (dy * cell + dx) * 4;
        scaled[di] = snap.rgba[si];
        scaled[di + 1] = snap.rgba[si + 1];
        scaled[di + 2] = snap.rgba[si + 2];
        scaled[di + 3] = snap.rgba[si + 3];
      }
    }
    img.paste(scaled, cell, cell, x, y + labelH);
  });

  return encodePNG(img.w, img.h, img.data);
}

/** Tạo trang preview.html xem trực tiếp toàn bộ 48 GIF trên trình duyệt. */
function buildPreviewHtml(manifest) {
  const groups = new Map();
  for (const item of manifest.items) {
    if (!groups.has(item.group)) groups.set(item.group, []);
    groups.get(item.group).push(item);
  }
  const sections = [...groups.entries()].map(([groupName, items]) => {
    const cards = items.map((it) => `
      <div class="card">
        <div class="previews">
          <div class="box checker">
            <img src="./emojis/${it.name}.gif" alt="${it.name} emoji" width="96" height="96" />
            <span>Emoji 128px · ${(it.emoji.bytes / 1024).toFixed(1)} KB</span>
          </div>
          <div class="box embed">
            <img src="./thumbnails/${it.name}.gif" alt="${it.name} thumbnail" width="128" height="128" />
            <span>Embed 256px · ${(it.thumbnail.bytes / 1024).toFixed(1)} KB</span>
          </div>
        </div>
        <div class="title">${it.label}</div>
        <div class="meta"><code>:${it.name}:</code> · <code>${it.effect}</code></div>
      </div>`).join("\n");
    return `<section><h2>${groupName}</h2><div class="grid">${cards}</div></section>`;
  }).join("\n");

  return `<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>TNC PixelFX Discord Pack (${manifest.items.length} hiệu ứng)</title>
  <style>
    :root { color-scheme: dark; }
    body { margin: 0; padding: 28px; background: #1e1f22; color: #f2f3f5; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }
    h1 { margin: 0 0 6px; font-size: 24px; color: #ffe066; }
    p.sub { margin: 0 0 28px; color: #b5bac1; font-size: 14px; }
    h2 { margin: 28px 0 14px; font-size: 18px; border-bottom: 1px solid #35373c; padding-bottom: 8px; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 16px; }
    .card { background: #2b2d31; border: 1px solid #383a40; border-radius: 12px; padding: 14px; }
    .previews { display: flex; gap: 10px; align-items: stretch; margin-bottom: 10px; }
    .box { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; padding: 10px; border-radius: 8px; }
    .box span { font-size: 11px; color: #b5bac1; }
    .checker { background: repeating-conic-gradient(#35373c 0% 25%, #232428 0% 50%) 50% / 14px 14px; }
    .embed { background: #2b2d31; border: 1px solid #404249; }
    img { image-rendering: pixelated; object-fit: contain; }
    .title { font-weight: 600; font-size: 14px; margin-bottom: 4px; }
    .meta { font-size: 12px; color: #949ba4; }
    code { background: #1e1f22; padding: 2px 6px; border-radius: 4px; color: #d6f2ff; }
  </style>
</head>
<body>
  <h1>TNC Manager — Bộ GIF & Animated Emoji Độc Quyền (PixelFX)</h1>
  <p class="sub">${manifest.items.length} hiệu ứng × 2 phiên bản (Emoji 128×128 nền trong suốt ≤ 256 KB + Embed Thumbnail 256×256 sắc nét). Tạo lúc ${manifest.generated_at}.</p>
  ${sections}
</body>
</html>`;
}

// ============================================================================
// MAIN
// ============================================================================
mkdirSync(EMOJI_DIR, { recursive: true });
mkdirSync(THUMB_DIR, { recursive: true });

const manifestItems = [];
const snapshots = [];
let overLimit = 0;

for (const item of ITEMS) {
  const fx = await fxlib.loadEffect(item.effect);
  const rendered = renderRawEffect(fx, {
    fps: 24,
    options: item.options,
    actor: item.actor,
  });
  const bounds = findContentBounds(rendered.clearFrames, rendered.w, rendered.h);
  const sqClear = rendered.clearFrames.map((f) => cropSquare(f, rendered.w, rendered.h, bounds, [0, 0, 0, 0]));
  const sqDark = rendered.darkFrames.map((f) => cropSquare(f, rendered.w, rendered.h, bounds, [0x2b, 0x2d, 0x31, 0xff]));

  const emojiPath = join(EMOJI_DIR, `${item.name}.gif`);
  const thumbPath = join(THUMB_DIR, `${item.name}.gif`);

  const emojiStats = exportEmojiGif(emojiPath, sqClear, bounds.side, rendered.fps);
  const thumbBytes = encodeGif(thumbPath, sqDark, bounds.side, rendered.fps, 256, {
    transparent: false,
    maxColors: 128,
  });

  if (emojiStats.bytes > MAX_EMOJI_BYTES) overLimit++;

  // Chọn khung đỉnh (frame ~45% thời lượng) để chụp contact sheet kiểm tra trực quan
  const peakIdx = Math.min(sqDark.length - 1, Math.max(0, Math.floor(sqDark.length * 0.45)));
  snapshots.push({
    shortLabel: item.name.toUpperCase().slice(0, 19),
    side: bounds.side,
    rgba: sqDark[peakIdx],
  });

  manifestItems.push({
    name: item.name,
    group: item.group,
    label: item.label,
    effect: item.effect,
    frames: rendered.n,
    emoji: { file: `emojis/${item.name}.gif`, size: 128, ...emojiStats },
    thumbnail: { file: `thumbnails/${item.name}.gif`, size: 256, fps: rendered.fps, bytes: thumbBytes },
  });

  console.log(
    `✅ ${item.name.padEnd(24)} | Emoji: ${(emojiStats.bytes / 1024).toFixed(1).padStart(5)} KB (${emojiStats.fps}fps/${emojiStats.maxColors}c) | Thumb: ${(thumbBytes / 1024).toFixed(1).padStart(5)} KB`,
  );
}

const manifest = {
  generated_at: new Date().toISOString(),
  total_effects: manifestItems.length,
  total_files: manifestItems.length * 2,
  all_emojis_under_256kb: overLimit === 0,
  items: manifestItems,
};

writeFileSync(join(OUT_ROOT, "manifest.json"), JSON.stringify(manifest, null, 2), "utf8");
writeFileSync(join(OUT_ROOT, "preview.html"), buildPreviewHtml(manifest), "utf8");
writeFileSync(join(OUT_ROOT, "contact_sheet.png"), buildVisualContactSheet(snapshots));

console.log(`\n🎉 Hoàn tất xuất ${manifestItems.length} hiệu ứng (${manifestItems.length * 2} file GIF) vào: ${OUT_ROOT}`);
if (overLimit > 0) {
  console.error(`⚠️ Có ${overLimit} emoji vượt 256 KB!`);
  process.exit(1);
}
