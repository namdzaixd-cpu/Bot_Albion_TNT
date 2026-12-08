# Bộ GIF Động & Animated Emoji Độc Quyền TNC (PixelFX Pack)

![Tổng quan 24 hiệu ứng PixelFX theo bảng màu phẩm chất Albion Online](/C:/Users/User/.gemini/antigravity/brain/d02dc47e-d6ff-4f2b-ac30-1d9f7be63b24/pixelfx_contact_sheet.png)

## 1. Cấu trúc đầu ra
Toàn bộ bộ tài nguyên được xuất bằng script tái sử dụng [export_pixelfx_discord_pack.mjs](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/scripts/export_pixelfx_discord_pack.mjs) vào thư mục `Bot_Albion_TNC/image/pixelfx_pack/`:

- **`emojis/` (24 file GIF — 128×128, nền trong suốt, 34.7–147.4 KB):** Đạt chuẩn giới hạn **≤ 256 KB** của Discord Animated Emoji, sẵn sàng tải thẳng lên **Server Settings → Emoji → Upload Emoji**.
- **`thumbnails/` (24 file GIF — 256×256, nền tối Discord Embed `#2b2d31`):** Giữ trọn ánh sáng additive glow sắc nét khi gắn vào `embed.set_thumbnail(...)` (tốn **0% CPU** bot).
- **[preview.html](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/image/pixelfx_pack/preview.html):** Mở trực tiếp bằng trình duyệt để xem động toàn bộ 48 GIF.
- **[manifest.json](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/image/pixelfx_pack/manifest.json):** Danh mục metadata, dung lượng và tên hiệu ứng gốc.

---

## 2. Danh mục đầy đủ 24 hiệu ứng (48 GIF)

### Nhóm 1: Objective Ping (`/objping`) — 16 hiệu ứng (4 loại × 4 phẩm chất Albion)
| Tên file | Hiệu ứng nguồn | Phẩm chất | Emoji (128px) | Thumbnail (256px) |
|---|---|---|---|---|
| `obj_chest_green` / `blue` / `purple` / `gold` | `pickups/chest-open` | Xanh lá / Xanh dương / Tím / Vàng | 68.7–69.7 KB | 398.9–410.1 KB |
| `obj_node_green` / `blue` / `purple` / `gold` | `pickups/crystal-shard` | Xanh lá / Xanh dương / Tím / Vàng | 73.5–76.7 KB | 346.4–380.8 KB |
| `obj_core_green` / `blue` / `purple` / `gold` | `scifi/energy-core` | Xanh lá / Xanh dương / Tím / Vàng | 141.7–147.4 KB | 495.2–519.7 KB |
| `obj_vortex_green` / `blue` / `purple` / `gold` | `arcane/portal` | Xanh lá / Xanh dương / Tím / Vàng | 126.1–145.1 KB | 790.6–912.6 KB |

### Nhóm 2: Core-Bank / SP Top / Duyệt đơn Onboarding — 4 hiệu ứng
| Tên file | Hiệu ứng nguồn | Ứng dụng | Emoji (128px) | Thumbnail (256px) |
|---|---|---|---|---|
| `tnc_achievement_gold` | `ui/achievement` | Vinh danh Top SP / Thành tích | 48.9 KB | 77.5 KB |
| `tnc_coin_collect_gold` | `ui/coin-collect` | Core-Bank / Cộng bạc | 42.9 KB | 188.3 KB |
| `tnc_confetti` | `ui/confetti` | Chúc mừng duyệt đơn / Sự kiện | 47.3 KB | 188.4 KB |
| `tnc_blessing_gold` | `holy/blessing` | Chào đón thành viên mới | 73.2 KB | 423.4 KB |

### Nhóm 3: Massing CTA / ZvZ Roles — 4 hiệu ứng
| Tên file | Hiệu ứng nguồn | Vai trò | Emoji (128px) | Thumbnail (256px) |
|---|---|---|---|---|
| `role_tank_cleave` | `melee/heavy-cleave` | Tank / Engage | 34.7 KB | 205.7 KB |
| `role_healer_ring` | `holy/heal-aoe` *(Healing Ring)* | Healer | 37.3 KB | 313.5 KB |
| `role_support_frost` | `ice/frost-nova` | Support / CC | 50.7 KB | 274.0 KB |
| `role_dps_fire` | `fire/fire-ring` | DPS | 98.5 KB | 455.4 KB |

---

## 3. Kiểm chứng chất lượng
- Kiểm tra tự động toàn bộ **48/48 file GIF** bằng `ffprobe`: đúng codec `gif`, kích thước chuẩn `128×128` (`emojis/`) và `256×256` (`thumbnails/`), **0 lỗi**, **100% Emoji dưới 256 KB** (lớn nhất chỉ `147.4 KB`).
- Đã kiểm tra trực quan toàn bộ 24 hiệu ứng qua `contact_sheet.png`: màu sắc 4 bậc phẩm chất Albion phân tách rõ, căn giữa gọn, pixel sắc nét (`flags=neighbor`).
