# Tính năng: Hệ thống Alo TTS & Đổi Giọng Đọc (`bot/cogs/alo_tts.py`)

## 1. Cơ chế hoạt động
- **Ngôn ngữ mặc định:** Tiếng Việt (`vi_nu` — Nữ chuẩn).
- **10 giọng đọc tích hợp** (chạy bằng `gTTS` + bộ lọc âm thanh `ffmpeg`, ổn định 100% trên Render không bị block IP cloud):
  - `vi_nu`: 🇻🇳 Tiếng Việt — Nữ (Mặc định)
  - `vi_nam`: 🇻🇳 Tiếng Việt — Nam (Trầm ấm)
  - `vi_nhanh`: 🇻🇳 Tiếng Việt — Nhanh (Call CTA/ZvZ)
  - `vi_cham`: 🇻🇳 Tiếng Việt — Chậm rõ
  - `vi_cao`: 🇻🇳 Tiếng Việt — Giọng cao (Vui nhộn)
  - `en_us` (Anh US), `en_uk` (Anh UK), `ja` (Nhật), `ko` (Hàn), `zh` (Trung).
- **Thứ tự ưu tiên chọn giọng:** Tham số `giong` trong `/alo` → Giọng cá nhân của user (`/alovoice`) → Giọng mặc định toàn server (`/alovoice pham_vi:Toàn server` — Officer) → `vi_nu`.
- **Lưu trữ bền vững:** Lưu tại Supabase `json_storage` khóa `tnc_alo_voices_v1.json` (không cần migration SQL).
- **Chống treo & tự phục hồi:**
  - `/alo` tự động kết nối vào voice channel nếu bot chưa vào voice hoặc bị rớt kết nối, và luôn đồng bộ `voice_sessions` để `_tts_worker` không bao giờ âm thầm bỏ qua câu đọc.
  - Làm sạch mention (`<@id>`), kênh (`<#id>`), emoji custom (`<a:name:id>`), URL và giới hạn tối đa `400` ký tự cho cả `/alo` lẫn chat voice.
  - Giới hạn thời gian phát `70s` (`asyncio.wait_for`), tự dừng audio bị kẹt, kiểm tra file MP3 không rỗng, và ghi log đầy đủ mọi lỗi FFmpeg trong `after_play`.

## 2. Danh sách lệnh
- `/alo <voice> <noi_dung> [giong]` — Đọc văn bản vào voice channel (tự join nếu bot chưa ở voice nào).
- `/alovoice <giong> [pham_vi]` — Đổi giọng đọc riêng của bạn hoặc mặc định toàn server (Officer).
- `/alojoin`, `/aloleave`, `/alonametoggle`, `/aloconfig`, `/alomute`, `/alounmute`.
