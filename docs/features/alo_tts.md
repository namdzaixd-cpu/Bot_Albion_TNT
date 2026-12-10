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
- **Chống treo, DAVE E2EE & tự phục hồi:**
  - **Khóa phiên bản thư viện Voice tương thích `discord.py==2.7.1`:** Ghim `davey>=0.1.6,<0.2` và `PyNaCl>=1.5.0,<1.6` trong `requirements.txt` để tránh lỗi DAVE E2EE của `davey 0.2.0` (khiến bot nối voice và nháy vòng xanh lá nhưng không truyền được khóa epoch mới → toàn bộ người nghe im lặng, không sinh traceback Python; tham chiếu `discord.py` Issues #10548, #10549, #10557).
  - **Pipeline giải mã PCM trực tiếp (`decode_mp3_to_pcm` + `_TrackedPCMAudio`):** Giải mã MP3 sang PCM `48kHz stereo s16le` bằng FFmpeg trực tiếp (không dùng `discord.FFmpegPCMAudio` vốn tự chèn `-blocksize 3840` và ẩn `stderr`). Tự động fallback về giọng gốc nếu bộ lọc `-af` gặp lỗi, tự đệm tail đủ bội số `3840` bytes + `40ms` im lặng tránh cắt cụt chữ cuối, và đếm chính xác số khung `20ms` (`frames_read`) phát ra.
  - **Chờ bắt tay DAVE (`_wait_for_voice_ready`):** Chờ tối đa `3.0s` cho tới khi `can_encrypt=True` trước khi đẩy khung âm thanh đầu tiên.
  - **Tự kiểm tra lúc khởi động & chẩn đoán trực tiếp:** Khi `on_ready`, bot tự kiểm tra `davey`, `PyNaCl`, `libopus`, `ffmpeg -version` và chạy thử `gTTS("Alo")` → `decode_mp3_to_pcm(..., "vi_nhanh")` ghi lên `system_logs` (`🔍 [ALO-TTS Env] ...`). Officer có thể chạy `/alodiag` bất cứ lúc nào để xem trạng thái Voice/DAVE/FFmpeg theo thời gian thực.
  - `/alo` tự động kết nối vào voice channel nếu bot chưa vào voice hoặc bị rớt kết nối, và luôn đồng bộ `voice_sessions` để `_tts_worker` không bao giờ âm thầm bỏ qua câu đọc.
  - Làm sạch mention (`<@id>`), kênh (`<#id>`), emoji custom (`<a:name:id>`), URL và giới hạn tối đa `400` ký tự cho cả `/alo` lẫn chat voice.
  - Giới hạn thời gian phát `70s` (`asyncio.wait_for`), tự dừng audio bị kẹt, kiểm tra file MP3 không rỗng, và ghi log đầy đủ kích thước PCM, trạng thái DAVE (`v`, `ep`, `enc`), số khung đã phát và mọi lỗi trong `after_play`.

## 2. Danh sách lệnh
- `/alo <voice> <noi_dung> [giong]` — Đọc văn bản vào voice channel (tự join nếu bot chưa ở voice nào).
- `/alovoice <giong> [pham_vi]` — Đổi giọng đọc riêng của bạn hoặc mặc định toàn server (Officer).
- `/alodiag` — Kiểm tra nhanh trạng thái Voice/DAVE E2EE/Opus/FFmpeg của hệ thống Alo TTS (Officer).
- `/alojoin`, `/aloleave`, `/alonametoggle`, `/aloconfig`, `/alomute`, `/alounmute`.
