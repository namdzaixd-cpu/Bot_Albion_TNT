# Implementation Plan: Sửa Lỗi `/alo` TTS & Bổ Sung Tùy Chọn Đổi Giọng Đọc

## 1. Nguyên nhân lỗi `/alo` không đọc văn bản
1. **Lệch trạng thái `voice_sessions` (`alo_cmd` & `_tts_worker`):** `alo_cmd` không đồng bộ `self.voice_sessions[guild.id]` và không kiểm tra `voice_client.is_connected()`, khiến `_tts_worker` âm thầm bỏ qua tin nhắn (`continue`) mà không báo lỗi hay ghi log.
2. **Worker có thể treo vĩnh viễn khi phát audio (`_tts_worker`):** `after_play` bỏ qua tham số `error`, còn `await finished.wait()` và `while vc.is_playing()` không có timeout — nếu `ffmpeg`/voice lỗi 1 lần thì toàn bộ hàng đợi TTS của server bị treo mãi.
3. **Văn bản trong `/alo` chưa được làm sạch:** Mention (`<@id>`), kênh (`<#id>`), emoji custom (`<a:name:id>`) và URL bị đưa thô vào TTS.
4. **Thiếu tùy chọn đổi giọng đọc:** Trước đây cố định 1 giọng `gTTS(lang="vi")` duy nhất.

## 2. Giải pháp triển khai
- **`bot/cogs/alo_tts.py`:**
  - Đồng bộ `voice_sessions` ngay trong `alo_cmd` & `on_message`; tự động kết nối/khôi phục `VoiceClient` nếu `voice_client` chưa kết nối hoặc bị đứt.
  - Làm sạch văn bản cho cả `/alo` lẫn chat voice (`clean_raw_text_for_tts`, giới hạn 400 ký tự).
  - Bọc `finished.wait()` với timeout `70s`, giới hạn vòng chờ `is_playing()`, kiểm tra file MP3 không rỗng, và log rõ mọi lỗi trong `after_play`.
  - Thêm **10 preset giọng đọc** ổn định 100% (dùng `gTTS` + bộ lọc âm thanh `ffmpeg`, mặc định **`vi_nu` — Tiếng Việt chuẩn**, kèm Nam trầm, Nhanh CTA/ZvZ, Chậm rõ, Giọng cao, Anh US/UK, Nhật, Hàn, Trung).
  - Thêm lệnh **`/alovoice`** (đổi giọng cá nhân hoặc mặc định toàn server — Officer) lưu bền vững trên Supabase `json_storage` (`tnc_alo_voices_v1.json`) và thêm tham số tùy chọn **`giong`** trực tiếp trong `/alo`.
- **`bot/cogs/about.py` & `README.md`:** Bổ sung `/alovoice` vào bảng lệnh Alo (TTS).
- **Kiểm thử:** Thêm `bot/tests/test_alo_tts_voices.py` + chạy toàn bộ `pytest` và kiểm chứng CI xanh `3/3` + Render live.
