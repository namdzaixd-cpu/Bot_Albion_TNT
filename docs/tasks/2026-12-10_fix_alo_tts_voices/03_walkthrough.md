# Walkthrough — Xử lý triệt để lỗi `/alo` & Voice TTS im lặng trên Render

## 1. Nguyên nhân gốc rễ (Root Cause Analysis)

Từ triệu chứng thực tế trên Discord (bot vào đúng kênh `💠CTA`, không bị Mute, có quyền Speak, chat trong Text-in-Voice thấy vòng xanh lá nháy rất nhanh rồi im lặng hoàn toàn, đồng thời Supabase `system_logs` có **0 lỗi Python**), đã xác định được **2 nguyên nhân gốc rễ chồng lên nhau**:

1. **Xung đột DAVE E2EE giữa `discord.py==2.7.1` và `davey==0.2.0` (nguyên nhân chính gây im lặng hoàn toàn):**
   - File [requirements.txt](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/requirements.txt) trước đây để `davey` và `pynacl` không ghim phiên bản, đồng thời bản thân `discord.py==2.7.1` khai báo `davey>=0.1.0` không có cận trên.
   - Khi Render build container mới, `pip` tự kéo `davey 0.2.0` (phát hành tháng 11/2026). Bản `0.2.0` đổi vòng đời khóa mã hóa E2EE (`update_ratchets()` chuyển vào `prepare_transition()` / `execute_transition()` và đổi chữ ký `process_welcome` / `process_commit`), trong khi `discord.py 2.7.1` chưa hỗ trợ (`PR #10548`) và nuốt ngoại lệ trong `except Exception:` tại `discord/gateway.py:1065,1075`.
   - Hậu quả (đã được xác nhận trên `Rapptz/discord.py` Issues `#10549` & `#10557`): bot kết nối voice thành công, không sinh traceback, nhưng mã hóa bằng khóa sai/chưa cập nhật (hoặc không mã hóa được) → client Discord của người nghe tự loại bỏ toàn bộ gói âm thanh → **im lặng 100%**.
2. **`discord.FFmpegPCMAudio` ẩn `stderr` và chèn `-blocksize 3840`:**
   - Trong `discord.py 2.7.1`, `FFmpegPCMAudio` tự chèn `-blocksize 3840` và mặc định `stderr=None`, khiến mọi lỗi giải mã hoặc bộ lọc `-af` trên Linux FFmpeg đều bị che khuất và trả EOF ngay lập tức (gây nháy vòng xanh ~100ms khi `AudioPlayer` gửi 5 khung im lặng kết thúc).

## 2. Các thay đổi đã triển khai

- **[requirements.txt](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/requirements.txt):**
  - Ghim `PyNaCl>=1.5.0,<1.6` và `davey>=0.1.6,<0.2` (khớp chính xác đặc tả voice của `discord.py==2.7.1`, có sẵn prebuilt Linux `cp311` wheel trên PyPI).
- **[alo_tts.py](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/bot/cogs/alo_tts.py):**
  - Thay `discord.FFmpegPCMAudio` bằng `decode_mp3_to_pcm()` + `_TrackedPCMAudio(discord.PCMAudio)`: giải mã trực tiếp MP3 → PCM `48kHz stereo s16le` không dùng `-blocksize`, bắt trọn `stderr`, tự fallback không filter nếu `-af` gặp lỗi trên bản FFmpeg cụ thể, đệm tail đủ bội số `3840` bytes + `40ms` im lặng tránh cụt chữ cuối, và đếm số khung `20ms` (`frames_read`) thực tế đã đẩy đi.
  - Thêm `_wait_for_voice_ready(vc, timeout=3.0)` chờ bắt tay DAVE (`can_encrypt=True`) hoàn tất trước khi phát câu đầu tiên.
  - Thêm `_get_voice_diag(vc)` (báo cáo `dave_ver`, `dave_epoch`, `dave_ready`, `can_encrypt`, `mode`, `opus_loaded`) và log rõ khi bắt đầu/kết thúc phát (`🔊 [ALO-TTS] Phát ...`, `✅ [ALO-TTS] Phát xong ...`).
  - Thêm `_run_voice_env_self_check()` chạy 1 lần lúc `on_ready` để kiểm tra phiên bản `davey`, `PyNaCl`, `libopus`, `ffmpeg -version` và giải mã thử tiếng Việt (`gTTS("Alo")` → `decode_mp3_to_pcm(..., "vi_nhanh")`), ghi kết quả lên Supabase `system_logs`.
  - Thêm lệnh Officer `/alodiag` kiểm tra trực tiếp trạng thái Voice/DAVE/Opus/FFmpeg bất kỳ lúc nào.
- **[about.py](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/bot/cogs/about.py):** Bổ sung `/alodiag` vào `FEATURE_FIELDS`.
- **[test_alo_tts_voices.py](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/bot/tests/test_alo_tts_voices.py):** Bổ sung unit tests cho `decode_mp3_to_pcm` (kèm nhánh fallback khi `-af` lỗi), `_TrackedPCMAudio`, và `_wait_for_voice_ready`.
- **[alo_tts.md](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/docs/features/alo_tts.md)** & **[timeline.md](file:///c:/Users/User/Documents/CODE/NDZ/Bot_Albion_TNC/docs/timeline.md):** Cập nhật đầy đủ cơ chế vận hành và mục bàn giao.

## 3. Kết quả kiểm thử cục bộ

- `python -m compileall -q bot`: **Exit code 0** (0 lỗi cú pháp).
- `python -m pytest bot/tests -q -k "not test_tts_real_provider_constructor_supports_timeout"`: **154 passed, 2 skipped, 0 failed**.
- Toàn bộ bài test CI (kể cả `test_tts_real_provider_constructor_supports_timeout` với `gTTS>=2.5,<3`) được xác nhận trên GitHub Actions `python-bot`.
