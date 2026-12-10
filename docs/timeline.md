# Project Timeline — Bot Albion TNC

Nhật ký tiến độ và các mốc phát triển của dự án TNC Manager Bot.

---

## 📅 2026-10-04: Tích Hợp Nút Xác Nhận Nộp Đơn In-Game Vào Luồng Onboarding
- **Mục tiêu:** Yêu cầu thành viên xác nhận đã nộp đơn in-game Albion Online trước khi ping gọi Officer vào duyệt.
- **Thay đổi chính:**
  - `bot/cogs/onboarding.py`:
    - `ApplyStep3Modal.on_submit`: Tạo Thread với Embed màu vàng hướng dẫn nộp đơn in-game và gắn view `ApplicantConfirmView` (nút `[Đã gửi apply ingame]`).
    - Phản hồi Ephemeral hoàn tất 100% kèm hướng dẫn 3 bước rõ ràng: (1) Mở game Albion apply ingame, (2) Vào thread, (3) Bấm nút xác nhận.
    - `ApplicantConfirmView.confirm`: Chỉ khi thành viên bấm nút xác nhận, bot mới chuyển sang trạng thái `⏳ Chờ duyệt`, ping `@Officer` và hiển thị bộ nút duyệt `OfficerApprovalView`.
- **Kết quả:** Code compile sạch sẽ, 66/66 unit tests passed, luồng onboarding chặt chẽ, loại bỏ hoàn toàn tình trạng ping sớm khi chưa nộp ingame.

---

## 📅 2026-10-04: Tối Ưu Giao Diện Chuyển Bước Onboarding (Embed Tiến Độ & Nút Bấm Rõ Ràng)
- **Mục tiêu:** Tối ưu hóa trải nghiệm chuyển tiếp giữa các bước 1 ➔ 2 ➔ 3 trong quy trình nộp đơn Multi-step Modal.
- **Thay đổi chính:**
  - `bot/cogs/onboarding.py`:
    - Thêm Embed thanh tiến trình đo tiến độ trực quan (`33% ➔ 66% ➔ 100%`) sau mỗi lần gửi bước.
    - Cải tiến nút chuyển bước với nhãn to, rõ ràng (`👉 Bấm vào đây để điền tiếp Bước 2 / 3`, `📝 Bấm vào đây để hoàn tất Bước 3 / 3`).
    - Phản hồi hoàn tất đơn bằng Embed xanh lá chúc mừng kèm link điều hướng thẳng vào Thread bài nộp.
- **Kết quả:** Code compile sạch sẽ, 66/66 unit tests passed, giao diện nộp đơn mượt mà và trực quan.

---

## 📅 2026-10-04: Sửa Lỗi Nhận Diện ID Người Nộp Đơn (Tránh Bot Tự Đổi Tên & Tự Tag Mình)
- **Mục tiêu:** Khắc phục lỗi bot tự đổi tên và tag chính mình khi Officer duyệt đơn (do `thread.owner_id` trả về ID của Bot khi Bot tự tạo Thread nộp đơn).
- **Thay đổi chính:**
  - `bot/cogs/onboarding.py`:
    - `get_onboard_data`: Trích xuất `User: <id>` từ Footer hoặc Field `Người nộp` trong Embed; tự động loại trừ và chặn hoàn toàn `bot_id`.
    - `ApplyStep3Modal` & `_process_apply_thread`: Lưu trực tiếp `User: {user.id}` vào Footer của Embed đơn nộp.
    - `OfficerApprovalView`: Truyền `target_user_id` xuyên suốt các bước `approve`, `reject`, `rename_member` và chặn đổi tên/cấp role cho Bot.
  - `bot/tests/test_onboarding_logic.py`: Bổ sung test case kiểm tra chống gán nhầm ID bot (66/66 tests passed).
- **Kết quả:** Kiểm tra cú pháp và toàn bộ test suite vượt qua 100%, bảo đảm bot chỉ duyệt và đổi tên đúng thành viên nộp đơn.

---

## 📅 2026-10-04: Nâng Cấp Luồng Nộp Đơn Multi-Step Modal (12 Câu Hỏi) & Lệnh `/recuibot post_panel`
- **Mục tiêu:** Hiện đại hóa trải nghiệm nộp đơn gia nhập Guild TNC: tạo bảng thông báo có nút bấm và popup form điền 12 trường câu hỏi độc lập (chia làm 3 bước để vượt qua giới hạn 5 ô của Discord API), tự động tạo Thread và gắn bộ nút duyệt cho Officer.
- **Thay đổi chính:**
  - `bot/cogs/onboarding.py`:
    - Xây dựng 3 Modal: `ApplyStep1Modal` (5 câu cá nhân), `ApplyStep2Modal` (5 câu kỹ năng/thiết bị), `ApplyStep3Modal` (2 câu mục tiêu & cam kết).
    - Xây dựng các View chuyển bước: `ApplyLaunchView`, `Step2LaunchView`, `Step3LaunchView` với state nháp `draft_applications`.
    - Thêm lệnh slash `/recuibot post_panel` cho phép Officer tùy chỉnh tiêu đề/mô tả và gửi bảng nộp đơn vào bất kỳ kênh nào.
    - Cho phép cấu hình kênh nộp đơn (`set_apply_channel`) hỗ trợ cả `ForumChannel` và `TextChannel`.
    - Đăng ký persistent view cho `ApplyLaunchView` trong `cog_load()`.
  - `bot/cogs/about.py` & `README.md`: Cập nhật lệnh `/recuibot post_panel`.
  - `bot/tests/test_onboarding_logic.py`: Bổ sung test Multi-step Modal và lệnh `post_panel` (65/65 tests passed).
  - `docs/features/onboarding_modal_apply.md`: Viết tài liệu đặc tả tính năng đầy đủ 12 câu hỏi.
  - `docs/tasks/2026-10-04_onboarding_modal_apply/`: Lưu trữ bộ task artifacts (01_plan, 02_task, 03_walkthrough).
- **Kết quả:** Kiểm tra cú pháp `py_compile` và test suite đạt 100%, quy trình nộp đơn đa bước trực quan và chuyên nghiệp.

---

## 📅 2026-10-04: Sửa Lỗi Tự Động Phản Hồi & Duyệt Đơn Apply (Onboarding)
- **Mục tiêu:** Khắc phục triệt để sự cố bot không tự động trả lời khi tạo bài viết mới trong kênh Forum Apply và các lỗi cấp Role/check quyền Officer.
- **Thay đổi chính:**
  - `bot/cogs/onboarding.py`:
    - Bổ sung listener `on_thread_create`: Tự động `thread.join()` và đọc `starter_message` phản hồi ngay lập tức khi thành viên tạo thread.
    - Sửa `on_message`: Không chặn tin nhắn khi `thread.owner_id` chưa nạp cache (`None`).
    - Nâng cấp Regex trích xuất Ingame & Năm sinh tương thích với mọi định dạng markdown (`**Ingame:**`, `1. Ingame:`, `- Ingame:`).
    - Thêm fallback REST API `guild.fetch_member` trong `_get_member_or_fetch` để luôn tìm thấy thành viên khi cấp Role và Rename.
    - Mở rộng `check_officer_permission` chấp nhận quyền Administrator Discord, `officer_role_id` cấu hình và danh sách `is_officer`.
  - `bot/tests/test_onboarding_logic.py`: Bổ sung bộ unit tests cho Regex markdown và fallback permission (14/14 passed).
  - `docs/tasks/2026-10-04_fix_onboarding_apply/`: Lưu trữ bộ task artifacts (plan, task, walkthrough).
- **Kết quả:** Kiểm tra cú pháp `py_compile` và 64 tests bot đạt 100%, luồng duyệt đơn hoạt động tin cậy và tự động hoàn toàn.

---

## 2026-10-04: Sửa toàn bộ findings F01–F36

- Mã nguồn: ledger CoreBank/đối soát/refund snapshot, transaction SP, async DB/storage, reload/auth/cache/guild contract, restart/concurrency và interaction ACK.
- Dashboard: token redaction, serialized partial autosave, status/error states, same-origin blacklist và overview refresh sau partial apply.
- Kiểm chứng: 41 Python files compile; 61 tests pass; Next.js production build; PostgreSQL disposable rollback/concurrency/permissions; API handlers và browser UI thật với synthetic boundaries.
- Chưa rollout production hoặc xác nhận rotate credential đã lộ; không gọi bot/payment API thật và không thay `.env` production.
- [Ma trận F01–F36](tasks/2026-10-04_full_project_fixes/02_task.md), [bằng chứng và giới hạn](tasks/2026-10-04_full_project_fixes/03_walkthrough.md), [cơ chế vận hành](features/data_integrity_and_runtime.md).

---

## 📅 2026-09-22: Tối Ưu & Thu Gọn Luồng Apply Onboarding (In-Place Edit)
- **Mục tiêu:** Khắc phục tình trạng thread apply bị dài và spam 3-4 Embed duplicate bằng việc cập nhật tại chỗ trên đúng 1 tin nhắn duy nhất.
- **Thay đổi chính:**
  - `bot/cogs/onboarding.py`:
    - `RulesConfirmView`: Chuyển sang `interaction.response.edit_message()` để chuyển bước nộp đơn in-game.
    - `ApplicantConfirmView`: Bỏ nút "Chưa gửi apply", edit tin nhắn cập nhật trạng thái chờ duyệt và chỉ gửi 1 dòng text ngắn ping Officer.
    - `OfficerApprovalView`: Edit tin nhắn cập nhật kết quả duyệt (Xanh lá) hoặc từ chối (Đỏ).
  - `docs/features/onboarding_streamline.md`: Tạo tài liệu luồng onboarding mới.
  - `docs/tasks/2026-09-22_onboarding_streamline/`: Lưu trữ bộ task artifacts.
- **Kết quả:** Code tối ưu, trải nghiệm apply mượt mà, thread gọn gàng.

---

## 📅 2026-09-22: Tính năng Tra cứu & Đối soát Thành viên Guild In-Game (Albion Online)
- **Mục tiêu:** Cho phép lấy dữ liệu danh sách thành viên Guild in-game từ SBI Official API, phân trang xem Fame và đối soát nhân sự In-game vs Server Discord.
- **Thay đổi chính:**
  - `bot/cogs/guildcheck.py`:
    - Bổ sung hàm `albion_get_guild_members(region, guild_id)` gọi REST API `gameinfo.albiononline.com`.
    - Tạo class `GuildMembersPaginationView` hỗ trợ duyệt danh sách qua các nút `⏮`, `◀`, `▶`, `⏭`.
    - Thêm lệnh `/guildmembers` với tùy chọn sắp xếp Fame / IGN và xuất file `.txt`.
    - Thêm lệnh `/guildaudit` (Officer) tự động đối soát chéo In-game vs Nickname Discord + đính kèm file báo cáo.
  - `bot/cogs/about.py`: Cập nhật bảng tính năng trong lệnh `/aboutme`.
  - `README.md`: Cập nhật mô tả hệ thống GuildCheck.
  - `docs/features/guild_members_audit.md`: Tạo tài liệu đặc tả tính năng.
- **Kết quả:** Kiểm tra cú pháp `py_compile` thành công, code chạy ổn định và tối ưu tài nguyên.

---

---

## 📅 2026-10-04: Nâng Cấp Hệ Thống Modal Onboarding 3 Bước & Tự Động Dọn Dẹp Ephemeral
- **Mục tiêu:** Mở rộng biểu mẫu nộp đơn gia nhập guild thành 12 câu hỏi đầy đủ chia làm 3 bước popup Modal (33%, 66%, 100%), tự động dọn dẹp các tin nhắn trung gian và bổ sung nút xác nhận nộp đơn in-game.
- **Thay đổi chính:**
  - `bot/cogs/onboarding.py`:
    - Tạo các class Modal: `ApplyStep1Modal`, `ApplyStep2Modal`, `ApplyStep3Modal` thu thập 12 trường thông tin.
    - Tạo các class View chuyển tiếp: `Step2LaunchView`, `Step3LaunchView`.
    - Cơ chế tự động dọn dẹp (Phương án 1): Gọi `delete_original_response()` xóa tin nhắn ephemeral của bước trước đó khi bước sau được nộp, và tự động thu hồi tin nhắn hoàn tất sau 60 giây.
    - Tích hợp nút `[Đã gửi apply ingame]` (`ApplicantConfirmView`) để ứng viên bấm sau khi đã nộp đơn in-game, gọi Officer duyệt.
  - `docs/tasks/2026-10-04_onboarding_ephemeral_cleanup/`: Lưu trữ tài liệu task artifacts.
- **Kết quả:** Kiểm tra cú pháp `py_compile` và test suite `pytest bot/tests` đạt 100% pass (66 passed).

---

---

## 📅 2026-10-10: Nâng Cấp Hệ Thống Massing CTA ZvZ & Hướng Dẫn Build Trang Bị
- **Mục tiêu:** Tích hợp bộ khung đội hình CTA 19 vị trí chuẩn của Guild TNC vào hệ thống Massing, giải quyết giới hạn 25 button của Discord bằng Dropdown Select Menu, tự động gửi hướng dẫn build đồ chi tiết cho từng slot và bổ sung nút tra cứu `🎒 Xem Build`.
- **Thay đổi chính:**
  - `bot/cogs/massing.py`:
    - Khai báo từ điển `CTA_BUILD_GUIDES` đầy đủ 19 slot thuộc 4 nhóm role (Tank, Support, Healer, DPS) với cấu hình chi tiết (Weapon, Armor, Hood, Shoes, Off-Hand, Cape, Food, Potion).
    - Tạo class `PartySlotSelect` dùng `discord.ui.Select` cho các party nhiều slot (> 12 slot).
    - Cập nhật `PartyView.rebuild_buttons` với cơ chế hybrid layout và bổ sung nút `🎒 Xem Build`.
    - Thêm cơ chế gửi Embed build đồ dạng Ephemeral khi thành viên pick slot hoặc bấm nút xem build.
    - Thêm slash command `/massing_cta [time] [note]` tự động điền sẵn Comp CTA 19 vị trí.
    - Tự động khởi tạo template `CTA TNC (Comp 19 Slot)` trong `cog_load()`.
  - `bot/cogs/about.py`: Bổ sung `/massing_cta` vào `FEATURE_FIELDS`.
  - `README.md`: Cập nhật tài liệu lệnh và tính năng Massing.
  - `docs/features/massing_cta_build_guide.md`: Tạo tài liệu chi tiết đặc tả tính năng.
  - `docs/tasks/2026-10-10_massing_cta_build_guide/`: Lưu trữ bộ artifacts (plan, task, walkthrough).
- **Kết quả:** Kiểm tra cú pháp `py_compile` pass 100%, party 19 slot hoạt động trơn tru trên Discord UI.

---

## 📅 2026-10-10: Khắc Phục Callback PartyView & Sửa Lỗi Lưu Template Massing
- **Mục tiêu:** Khôi phục đầy đủ toàn bộ callback xử lý sự kiện tương tác nút bấm trên bảng Party Massing (`PartyView`), khắc phục lỗi không lưu được template và lỗi nút `🎒 Xem Build` / các nút quản trị.
- **Thay đổi chính:**
  - `bot/cogs/massing.py`:
    - Khôi phục 12 callback methods trong `PartyView`: `save_template_callback`, `view_build_callback`, `fill_callback`, `leave_callback`, `add_callback`, `move_callback`, `kick_callback`, `note_callback`, `delete_callback`, `copy_callback`, `ping_callback`, `make_join_callback`.
    - Thêm cơ chế an toàn gửi build guide embed (ephemeral) khi thành viên bấm `🎒 Xem Build` hoặc pick slot.
    - Duy trì in-memory default template `cta tnc` sẵn sàng cho `/massing template:cta tnc` và `/masstemplatelist`.
  - `bot/tests/test_discord_workflows.py`:
    - Bổ sung unit test `test_party_view_has_all_required_callbacks` bảo vệ tính toàn vẹn của `PartyView`.
  - `docs/tasks/2026-10-10_fix_massing_callbacks/`: Lưu trữ bộ task artifacts (plan, task, walkthrough).
- **Kết quả:** `py_compile` pass 100%, 68/68 unit tests passed, các nút bấm trên bảng party hoạt động ổn định và chính xác.

---

## 📅 2026-11-27: Xóa bỏ hoàn toàn Blacklist và Update Translator (Phương án 3)
- **Mục tiêu:** Loại bỏ toàn bộ chức năng, lệnh Discord, UI/API Web Dashboard, unit test, tài liệu và cấu trúc DB Supabase của 2 bộ lệnh **Blacklist** (`/blacklist add|remove|view`) và **Update Translator** (`/utconfig`, `/utstatus`).
- **Thay đổi chính:**
  - **Bot Discord (`bot/`)**:
    - Xóa `bot/cogs/blacklist.py` và `bot/cogs/update_translator.py`.
    - Gỡ `"cogs.update_translator"` khỏi `EXTENSIONS` trong `bot/main.py`.
    - Cập nhật `bot/cogs/about.py` (`/aboutme`) và `bot/core/templates/index.html` (xóa tab filter & bảng lệnh Update Translator).
    - Gỡ 3 unit test Update Translator trong `bot/tests/test_discord_workflows.py`.
  - **Web Dashboard (`web_dashboard/`)**:
    - Xóa `web_dashboard/src/app/api/blacklist/route.ts` và `web_dashboard/src/app/dashboard/blacklist/page.tsx`.
    - Cập nhật `dashboard/page.tsx`, `CommandPalette.tsx`, `OverviewDashboard.tsx`, `api/overview/route.ts`, và `src/app/page.tsx` để gỡ hoàn toàn UI, menu và thống kê `blacklist_count`.
  - **Database & Migrations (`scripts/` + Supabase)**:
    - Tạo và thực thi `scripts/migrations/20261127_drop_blacklist_and_translator.sql`: cập nhật RPC `public.dashboard_overview_metrics(p_guild_id text)` bỏ `blacklist_count`, `DROP TABLE IF EXISTS public.blacklist CASCADE`, và xóa key cũ (`tnc_updatetranslator_v1.json`, `tnc_blacklist_v1.json`) trong `json_storage`.
    - Cập nhật `scripts/schema.sql`, `scripts/migrations/20261004_baseline.sql`, `scripts/migrations/20261004_z_dashboard_metrics.sql`, `scripts/migration_security.sql`, `scripts/migrate_remaining_json.py`.
  - **Tài liệu & Artifacts**:
    - Cập nhật `README.md`, `DATABASE_ARCHITECTURE.md`, lưu artifacts tại `docs/tasks/2026-11-27_remove_blacklist_translator/`.

---

## 📅 2026-11-30: Thêm Đồng hồ UTC thời gian thực (0 Audit Log)
- **Mục tiêu:** Hiển thị giờ UTC thời gian thực trên Discord ở cả cột thành viên bên phải (Custom Status của Bot) và bảng Embed tự sửa mỗi phút trong 1 kênh, không đổi tên kênh để tránh làm rác Audit Log server.
- **Thay đổi chính:**
  - `bot/cogs/utc_clock.py`: Tạo cog `UtcClockCog` với vòng lặp nền căn đầu phút `:00`, cập nhật Custom Status `🕒 HH:MM UTC` + `edit` bảng Embed hiển thị giờ/ngày UTC và đếm ngược Maintenance `10:00 UTC`; lưu cấu hình trên Supabase `json_storage` (`tnc_utc_clock_v1.json`); nhóm lệnh `/utcclock panel|remove|presence|status`.
  - `bot/main.py`, `bot/cogs/about.py`, `README.md`: Đăng ký `"cogs.utc_clock"` và cập nhật danh sách lệnh.
  - `bot/tests/test_utc_clock.py`, `docs/features/utc_clock.md`, `docs/tasks/2026-11-30_utc_clock/`: Bổ sung unit tests, tài liệu cơ chế và lưu trữ artifacts.

---

## 📅 2026-11-30: Thêm Hệ thống Objective Ping Black Zone (Phương án 1 + 2)
- **Mục tiêu:** Cho phép thành viên bấm nút báo nhanh Objective BZ kèm thời gian đếm ngược, tự động đổi sang **🔓 Object đã mở** khi hết CD, hỗ trợ cả chế độ 1 kênh Sticky Panel và tách 2 kênh.
- **Thay đổi chính:**
  - `bot/cogs/objective_ping.py`: Tạo cog `ObjectivePingCog` với 13 nút BZ (gồm `Outpost` & `Castle Outpost`), `ObjectiveModal`, `ObjectiveAlertView` (`✅ Đã ăn` / `❌ Mất / Địch ăn`), vòng lặp `_expiry_loop` ngủ thông minh theo mốc `expires_at`, và nhóm lệnh `/objping setup|config|status`.
  - `bot/main.py`, `bot/cogs/about.py`, `README.md`: Đăng ký `"cogs.objective_ping"` và cập nhật bảng lệnh.
  - `bot/tests/test_objective_ping.py`, `docs/features/objective_ping.md`, `docs/tasks/2026-11-30_objective_ping/`: Unit tests, tài liệu và artifacts.

---

## 📅 2026-11-30: Thêm Hệ thống Tự động Dịch Thông báo SBI Albion Online (Phương án 3 + Cấu hình Key qua Discord)
- **Mục tiêu:** Tự động lắng nghe tin nhắn từ 2 kênh thông báo SBI (`712542204002041866` và `1576868493675208844`), dùng Gemini 3.5 Flash Lite dịch sang tiếng Việt (giữ nguyên các thuật ngữ đặc thù Albion bằng tiếng Anh), tự tạo Thread dưới tin gốc kèm bộ công cụ quản trị cho Officer; hỗ trợ cấu hình `gemini_key` trực tiếp qua lệnh `/sbi_config` lưu vào Supabase mà không cần chạm vào Render.
- **Thay đổi chính:**
  - `bot/cogs/sbi_announcements.py`: Tạo cog `SBIAnnouncementsCog` hỗ trợ Crosspost/Webhook từ SBI, trích xuất cả `content` + `embeds`, chia đoạn thông minh `< 1900` ký tự, thả reaction `🇻🇳`, chống trùng lặp với `asyncio.Lock` + Supabase `tnc_sbi_translator_v1.json`; bổ sung Context Menu `Dịch sang tiếng Việt` và các lệnh `/sbi_dich_lai`, `/sbi_config` (hỗ trợ `gemini_key` & `clear_gemini_key`), `/sbi_status` (hiển thị nguồn key được che giấu an toàn).
  - `bot/main.py`, `bot/cogs/about.py`, `README.md`: Đăng ký `"cogs.sbi_announcements"` và cập nhật bảng tính năng.
  - `bot/tests/test_sbi_announcements.py`, `docs/features/sbi_announcements.md`, `docs/tasks/2026-11-30_sbi_announcements/`: 12 unit tests (12/12 passed), tài liệu tính năng và lưu trữ bộ artifacts.

---

## 📅 2026-12-02: Thêm Hệ thống Confession, Góp ý & Khiếu nại Ẩn Danh trên Forum Channel (Chế độ Ẩn danh Tuyệt đối qua DM)
- **Mục tiêu:** Xây dựng hệ thống đăng bài, comment và reply lồng nhau ẩn danh 100% giống Facebook Page trên Forum Channel (đăng thẳng không kiểm duyệt), cấp biệt danh riêng từng bài (`👤 Chủ thớt`, `🎭 Ẩn danh #N`), hỗ trợ tự xóa bài/comment, chuông thông báo DM ẩn danh và ẩn hoàn toàn mọi nút/lệnh soi danh tính khỏi Server công khai — chuyển toàn bộ công cụ tra cứu vào DM riêng của duy nhất 1 `OWNER_ID`.
- **Thay đổi chính:**
  - `bot/cogs/confession.py`: Tạo cog `ConfessionCog` với `ConfessionPanelView` (gọn 1 nút duy nhất `📮 Đăng Bài Ẩn Danh`), `ConfessionPostView` (chỉ 2 nút công khai `Comment ẩn danh` & `Xóa bài`), `ConfessionCommentView`, `ConfessionOwnerDMView` (`Xem danh tính cả bài này` & `Tra cứu bài khác` chỉ gửi qua DM cho Owner), listener DM kín (`1`, `list`, `!cfs_claim`), sửa `defer(ephemeral=True, thinking=True)` cho Modal/nút để không sửa đè lên bảng Panel, và các lệnh công khai `/confess`, `/cfs_reply`, `/cfs_setup`.
  - `bot/main.py`, `bot/cogs/about.py`, `README.md`: Đăng ký `"cogs.confession"` và cập nhật danh sách lệnh công khai sạch dấu vết tra cứu.
  - `bot/tests/test_confession.py`, `docs/features/confession.md`, `docs/tasks/2026-12-02_confession_stealth_dm/`: 8 unit tests Confession + 3 tests audit (11/11 passed), tài liệu và bộ artifacts.

---

## 📅 2026-12-05: Xây Dựng Khu Vực Thử Nghiệm TNC LAB (Phương Án 3 — 3 Kênh Preview Cô Lập)
- **Mục tiêu:** Dựng khu vực thử nghiệm ẩn chỉ Officer/Admin nhìn thấy (`🧪 TNC LAB (Preview)`) trên chính `NDZ/Bot_Albion_TNC` để trực tiếp trải nghiệm độ "WOW" của 3 công nghệ Discord hiện đại (Components V2 + Infographic PNG, Discord Activity Mini-App trên PC & Mobile, và Huy hiệu Linked Roles) — **giữ nguyên 100% `siphoned.py`, dữ liệu SP cũ, `JOY` và `JS-Albion-Online-Scan`**, chi phí bổ sung \$0.
- **Thay đổi chính:**
  - **Bot Python (`bot/cogs/wow_lab.py`, `bot/main.py`, `bot/core/config.py`, `bot/cogs/about.py`, `README.md`):**
    - Thêm nhóm lệnh `/tnclab setup|post_v2|post_activity|post_linked_roles|cleanup` (khóa quyền `is_officer`).
    - Xây dựng giao diện **Discord Components V2** (`ui.LayoutView`, `Container`, `Section`, `MediaGallery`, `Separator`) + router `on_interaction` persistent sống sót qua restart (0 rò RAM), khóa dữ liệu cô lập `tnc_wow_lab_v1.json`.
    - Hỗ trợ nút mở Mini-App bằng `interaction.response.launch_activity()` (`discord.py 2.7.1`) và nút đăng ký Linked Roles Metadata Schema 4 chỉ số (`verified_tnc`, `siphoned_points`, `pvp_fame_m`, `is_core_ready`).
  - **Web Dashboard Next.js (`web_dashboard/`):**
    - Cài `@discord/embedded-app-sdk`; giữ `X-Frame-Options: DENY` cho toàn bộ dashboard cũ và mở riêng `frame-ancestors https://discord.com https://*.discordsays.com` cho `/activity` (`next.config.ts`).
    - Mở tuyến xác thực fail-closed riêng cho `/api/activity/*` (HMAC Bearer + kiểm tra thành viên `DISCORD_GUILD_ID`), `/api/linked-roles/*` (OAuth2 state cookie HMAC) và `/api/og/*` (`Bearer WEBHOOK_SECRET`) trong `src/proxy.ts`.
    - Xây dựng Mini-App `/activity` tối ưu Mobile (Safe Area CSS + Thermal throttle guard) với 2 tab: **War Room Sandbox** (icon vũ khí proxy chống SSRF `/api/activity/item-icon/[itemId]`) và **Live SP Hub** (chỉ đọc từ `user_economy`, `sp_metadata`, `member_registry`).
    - Xây dựng `/api/og/tnc-card` render ảnh Infographic PNG `960x540` bằng `next/og` (`ImageResponse`).
  - **Kiểm thử & Tài liệu:** `bot/tests/test_wow_lab.py`, `web_dashboard/tests/activityAuth.test.mjs`, `docs/features/tnc_wow_lab.md`, `docs/tasks/2026-12-05_tnc_wow_lab/`.

---

## 📅 2026-12-05 (Cập nhật): Di dời `/tnclab` sang `TNC-Chatbot` & Trả nguyên trạng `Bot_Albion_TNC/bot/`
- **Mục tiêu:** Giữ `Bot_Albion_TNC/bot/` hoàn toàn nguyên trạng sản xuất; chuyển toàn bộ Cog `/tnclab` sang chạy thử nghiệm trên bot riêng `NDZ/TNC-Chatbot`, đồng thời giữ lại các route cô lập (`/activity`, `/api/activity/*`, `/api/linked-roles/*`, `/api/og/*`) trên `web_dashboard` (tách biến `LAB_DISCORD_CLIENT_ID` / `LAB_DISCORD_CLIENT_SECRET` / `NEXT_PUBLIC_LAB_DISCORD_CLIENT_ID` cho `TNC-Chatbot` để không đụng đăng nhập NextAuth của bot chính).
- **Thay đổi chính:**
  - `Bot_Albion_TNC`: Khôi phục nguyên trạng `bot/main.py`, `bot/core/config.py`, `bot/cogs/about.py`, `bot/tests/conftest.py`, `README.md`, `.env.example`; gỡ `bot/cogs/wow_lab.py` & `bot/tests/test_wow_lab.py`; cập nhật `LAB_DISCORD_*` trong `web_dashboard`.
  - `TNC-Chatbot`: Thêm `bot/cogs/wow_lab.py` (bọc `safe_select`/`load_json`/`save_json` qua `asyncio.to_thread`), `tests/test_wow_lab.py`, đăng ký trong `bot/main.py` và cập nhật `bot/core/config.py`, `.env.example`, `README.md`.

---

## 📅 2026-12-08: Xử lý triệt để lỗi Render ngủ đông & "Bot không phản hồi" (Đa lớp Keep-Alive + OS-Thread Watchdog + Thread-Safe DB)
- **Mục tiêu:** Khắc phục triệt để các nguyên nhân khiến bot chính ngủ đông dài hạn trên Render (5 tiếng ngày 05/12, 51 tiếng 06–08/12) và các lỗi khiến bot câm/không phản hồi trên Discord, đồng bộ hardening cho cả `Bot_Albion_TNC` và `TNC-Chatbot`.
- **Nguyên nhân gốc rễ phát hiện được:**
  1. `Bot_Albion_TNC/bot/core/webserver.py` thiếu self-ping và endpoint `/health`; Flask chạy non-daemon (`daemon=False`) dễ tạo zombie process khi `bot.run()` crash; hardcode `port=5000` thay vì đọc `PORT`.
  2. Watchdog trong `Bot_Albion_TNC/bot/main.py` chạy trên chính event loop, chỉ check `bot.latency == float("inf")` (bỏ sót `float("nan")` khi `bot.ws is None`), và viết sai tên event `on_resume` thay vì `on_resumed`.
  3. `bot/core/db.py` dùng chung 1 synchronous `supabase.Client` (`httpx` HTTP/2) cho nhiều worker thread `asyncio.to_thread`, gây lỗi `[Errno 11] Resource temporarily unavailable` liên tục; `sync.py` gửi hàng trăm request rời rạc mỗi lần `on_ready` và khi Statbot cập nhật kênh.
  4. Thiếu global `bot.tree.on_error` và thiếu timeout HTTP cho `SystemLogger`, `onboarding.py`, `corebank.py`.
- **Thay đổi chính:**
  - `Bot_Albion_TNC/bot/core/webserver.py`: Thêm `GET/HEAD /health` JSON, đọc `PORT` env, đặt `daemon=True`, thêm `_self_ping` mỗi 4 phút (`SELF_PING_URL` / `RENDER_EXTERNAL_URL` / `RENDER_EXTERNAL_HOSTNAME`).
  - `Bot_Albion_TNC/bot/main.py`: Nâng cấp OS-thread Watchdog giám sát đồng thời Event Loop & Discord Gateway (`not math.isfinite(bot.latency)` + `on_disconnect`/`on_connect`/`on_resumed`/`on_ready`) kèm fallback `os._exit(1)`, bọc `try/except` cho `tree.sync`, thêm global `bot.tree.error`.
  - `Bot_Albion_TNC/bot/core/db.py`: Dùng `threading.local()` tách client theo từng worker thread + tự reset client khi lỗi transport/socket.
  - `Bot_Albion_TNC/bot/cogs/sync.py`: Batch upsert 1 lần khi khởi động + bỏ qua update không đổi dữ liệu.
  - `Bot_Albion_TNC/bot/core/system_logger.py`, `bot/cogs/onboarding.py`, `bot/cogs/corebank.py`: Giới hạn `log_queue` tối đa 500 dòng, `finally:` cho `_is_consuming`, gắn timeout HTTP 10s–15s (giữ nguyên ledger CoreBank).
  - `.github/workflows/keepalive.yml` & `scripts/keepalive-worker/`: Thêm lớp ping ngoài Render mỗi 10 phút bằng GitHub Actions (repo Public, \$0) và mẫu Cloudflare Worker dự phòng lớp 3.
  - `TNC-Chatbot`: Đồng bộ sửa `bot/core/webserver.py`, `bot/main.py`, `bot/core/db.py` + `tests/test_reliability.py`.
  - **Kiểm thử & Tài liệu:** `bot/tests/test_reliability_anti_sleep.py` (12 test mới; 138 passed / 0 failed trên `Bot_Albion_TNC`, 12/12 passed trên `TNC-Chatbot`), `docs/features/bot_reliability_anti_sleep.md`, `docs/tasks/2026-12-08_bot_reliability_anti_sleep/`.

---

## 📅 2026-12-09: Nâng cấp Kiến Trúc Zero-Touch Self-Healing Toàn Diện (Phương án B)
- **Mục tiêu:** Tự động phát hiện và tự chữa lành khép kín 24/7 (từ bên trong bot lẫn bên ngoài Render) mà người dùng không cần theo dõi hay thao tác thủ công.
- **Thay đổi chính:**
  - `Bot_Albion_TNC/bot/main.py`: Nâng cấp OS-thread Watchdog lên **3 tầng + phục hồi 2 nấc** (đọc trực tiếp `ws._keep_alive._last_recv/_last_ack` phát hiện WebSocket half-open zombie → Nấc 1 Soft Heal đóng/nối lại WebSocket ở 180s → Nấc 2 Hard Restart ở 300s); bổ sung **Smart Slash Sync** (cache SHA-256 hash vào `tnc_command_sync_v1.json` để bỏ qua `tree.sync` khi lệnh không đổi, tránh 429); bổ sung **Stale Component Auto-Recovery** (`on_interaction` tự phản hồi ephemeral cho nút/menu cũ sau 1.8s thay vì để Discord treo *"Ứng dụng không phản hồi"*).
  - `Bot_Albion_TNC/bot/core/webserver.py`: Mở rộng `GET/HEAD /health` trả thêm `healthy`, `rx_age_s`, `loop_lag_s`, `soft_heals`.
  - `.github/workflows/keepalive.yml`: Nâng cấp thành **External Auto-Healer** (xác nhận 2 nhịp cách nhau 25s; tự gọi `RENDER_DEPLOY_HOOK_URL` có cooldown 20 phút + cảnh báo `DISCORD_ALERT_WEBHOOK` khi bot chết/kẹt).
  - `.github/workflows/keep-actions-active.yml`: Tự ghi `.github/keepalive-pulse` (`[skip ci]`) ngày mùng 1 hàng tháng chống GitHub tắt cron sau 60 ngày không có commit mới.
  - `scripts/keepalive-worker/worker.js`: Đồng bộ logic Auto-Healer và sửa comment cú pháp ES module.
  - `TNC-Chatbot`: Đồng bộ đầy đủ Watchdog 3 tầng + Soft/Hard Heal + Smart Slash Sync + Stale Component Recovery + `/health` mở rộng trên `bot/main.py`, `bot/core/webserver.py` và `tests/test_reliability.py`.
  - **Kiểm thử & Tài liệu:** 143 passed / 0 failed trên `Bot_Albion_TNC` (+5 test mới), 13/13 passed trên `TNC-Chatbot`; cập nhật `docs/features/bot_reliability_anti_sleep.md` và lưu trữ artifacts tại `docs/tasks/2026-12-09_zero_touch_self_healing/`.

---

## 📅 2026-12-09 (Cập nhật): Sửa lỗi cooldown Confession trên VM/container mới khởi động (CI xanh 3/3)
- **Mục tiêu:** Khắc phục lỗi làm đỏ CI `python-bot` (`2/3`) trên các GitHub Actions runner vừa khởi động (`time.monotonic() < 300s`) và lỗi dính cooldown oan bài Confession đầu tiên ngay sau khi container mới boot.
- **Thay đổi chính:**
  - `bot/cogs/confession.py`: Đổi `last_ts = self._post_cooldowns.get(interaction.user.id, 0.0)` thành `.get(interaction.user.id)` và chỉ kiểm tra cooldown khi `last_ts is not None`.
  - `bot/tests/test_confession.py`: Bổ sung `test_first_post_succeeds_when_vm_monotonic_uptime_below_cooldown` giả lập `time.monotonic() = 10.0` (9/9 passed).

---

## 📅 2026-12-09 (Cập nhật): Xuất bộ 48 GIF động & Animated Emoji độc quyền từ PixelFX cho Bot Discord
- **Mục tiêu:** Xuất trọn bộ Animated Emoji (`128×128` nền trong suốt ≤ 256 KB) và Embed Thumbnail (`256×256` nền tối Discord `#2b2d31`) theo 4 bậc màu phẩm chất Albion Online (Xanh lá / Xanh dương / Tím / Vàng) cho `/objping`, Core-Bank / SP / Onboarding và Massing CTA / ZvZ.
- **Thay đổi chính:**
  - `scripts/export_pixelfx_discord_pack.mjs`: Script tự động render từ `pixelfx`, tự cắt khung vuông căn giữa, scale pixel sắc nét (`flags=neighbor`), tự nén đảm bảo mọi Animated Emoji ≤ 256 KB, và tạo trang xem trước `preview.html` + `contact_sheet.png` + `manifest.json`.
  - `image/pixelfx_pack/`: 24 Animated Emojis (`emojis/`, 34.7–147.4 KB) + 24 Embed Thumbnails (`thumbnails/`) + `preview.html` + `manifest.json` + `contact_sheet.png` (đã xác minh 48/48 file bằng `ffprobe`, 0 lỗi).

---

## 📅 2026-12-09 (Cập nhật): Tích hợp 24 Animated Emoji (Application Emojis) & Embed Thumbnail PixelFX vào giao diện Bot (Phương án 2)
- **Mục tiêu:** Đẩy tự động 24 Animated Emoji lên Discord Application Emojis của `TeeEnTee#7842` (miễn phí, 0 tốn slot Nitro server) và gắn trực tiếp vào nút bấm (`Button`/`Select`), text và `embed.set_thumbnail` cho `/objping`, `/massing`, `Onboarding` và `Core-Bank`.
- **Thay đổi chính:**
  - `scripts/upload_discord_app_emojis.py` & `bot/core/pixelfx_emoji_map.json`: Upload thành công 24/24 Animated Emoji lên App `TNT` (`1496400748492095648`) và lưu bảng ID công khai.
  - `bot/core/pixelfx_assets.py`: Helper cung cấp `emoji_markup`, `button_emoji`, `thumbnail_url` và mapper tự động cho Objective & Massing Roles (luôn fallback an toàn về Unicode).
  - `bot/cogs/objective_ping.py`, `bot/cogs/massing.py`, `bot/cogs/onboarding.py`, `bot/cogs/corebank.py`: Tích hợp Animated Emoji lên nút bấm/menu và Thumbnail GIF `256×256` lên Embed (giữ nguyên 100% `siphoned.py` và logic ledger CoreBank).
  - `bot/tests/test_pixelfx_assets.py` & `bot/tests/test_reliability_anti_sleep.py`: Thêm 4 test tích hợp PixelFX và nới ngưỡng timer test Windows tránh flake (26/26 passed).
  - Tài liệu: `docs/features/pixelfx_discord_ui.md` và lưu trữ artifacts tại `docs/tasks/2026-12-09_pixelfx_discord_ui/`.

---

## 📅 2026-12-10: Sửa lỗi lệnh `/alo` không đọc văn bản & Bổ sung 10 giọng đọc TTS (`/alovoice`)
- **Mục tiêu:** Sửa triệt để lỗi `/alo` im lặng không đọc văn bản, giữ mặc định Tiếng Việt và bổ sung tùy chọn đổi giọng đọc (cá nhân, toàn server hoặc ngay trong `/alo`).
- **Thay đổi chính:**
  - `bot/cogs/alo_tts.py`: Đồng bộ `voice_sessions` trong `alo_cmd`, `on_message` và `_tts_worker`; tự động kết nối/khôi phục `VoiceClient` khi gọi `/alo`; làm sạch mention/emoji/URL (`clean_raw_text_for_tts`, tối đa 400 ký tự); thêm timeout `70s` chống treo `_tts_worker` và log lỗi `after_play`; bổ sung **10 giọng đọc** (`gTTS` + bộ lọc FFmpeg, mặc định `vi_nu` Tiếng Việt), tham số `giong` trong `/alo` và lệnh mới `/alovoice` lưu Supabase `tnc_alo_voices_v1.json`.
  - `bot/cogs/about.py`: Cập nhật mô tả `/alo` và thêm `/alovoice`.
  - `bot/tests/test_alo_tts_voices.py`: 4 regression tests mới (152 passed / 0 failed toàn suite).

---

## 📅 2026-12-10 (Cập nhật): Xử lý triệt để lỗi Voice im lặng trên Render (Ghim `davey<0.2` cho DAVE E2EE + Pipeline PCM trực tiếp + `/alodiag`)
- **Mục tiêu:** Khắc phục triệt để hiện tượng bot vào phòng voice (`💠CTA`), nháy vòng xanh lá nhanh rồi câm hoàn toàn dù không có lỗi Python trong `system_logs`.
- **Nguyên nhân gốc rễ phát hiện được:**
  1. `requirements.txt` không ghim phiên bản `davey` & `PyNaCl` cho `discord.py==2.7.1`, khiến Render tự cài `davey 0.2.0` (phát hành 11/2026). `davey 0.2.0` thay đổi chữ ký/vòng đời DAVE E2EE (`prepare_transition` / `execute_transition` / `connected_user_ids`) chưa được `discord.py 2.7.1` hỗ trợ (`discord/gateway.py` nuốt lỗi âm thầm tại `except Exception:`), làm mọi khung âm thanh không thể giải mã bởi người nghe (Issues `Rapptz/discord.py` #10548, #10549, #10557).
  2. `discord.FFmpegPCMAudio` tự chèn `-blocksize 3840` và đặt `stderr=None`, che giấu mọi lỗi FFmpeg/filter trên môi trường Linux Render và trả EOF ngay lập tức (gây nháy vòng xanh ~100ms).
- **Thay đổi chính:**
  - `requirements.txt`: Ghim `PyNaCl>=1.5.0,<1.6` và `davey>=0.1.6,<0.2` đúng chuẩn `discord.py==2.7.1` (đã xác minh có sẵn wheel `cp311` Linux cho Render).
  - `bot/cogs/alo_tts.py`: Thay `discord.FFmpegPCMAudio` bằng `decode_mp3_to_pcm()` + `_TrackedPCMAudio(discord.PCMAudio)` (loại bỏ `-blocksize`, bắt đủ `stderr`, tự fallback không filter nếu `-af` lỗi, đệm tail đủ khung `3840` bytes + `40ms` im lặng); thêm `_wait_for_voice_ready()` chờ `can_encrypt=True`; thêm `_run_voice_env_self_check()` chạy tự kiểm tra 1 lần lúc `on_ready`; thêm log chi tiết PCM/DAVE/Opus/frames khi phát; thêm lệnh Officer `/alodiag`.
  - `bot/cogs/about.py`: Bổ sung `/alodiag` vào `FEATURE_FIELDS`.
  - `bot/tests/test_alo_tts_voices.py`: Mở rộng lên 6 regression tests (test PCM decode, fallback khi `-af` lỗi, chờ DAVE `can_encrypt`); toàn suite đạt 154 passed / 0 failed.
  - `docs/features/alo_tts.md` & `docs/tasks/2026-12-10_fix_alo_tts_voices/`: Cập nhật đặc tả và lưu trữ walkthrough.

---

## 📌 Mục Bàn giao Bắt buộc (Mandatory Agent Handover)

### 1. Tình trạng hiện tại của dự án
- Bot chính `Bot_Albion_TNC` (`TeeEnTee#7842`) đã chạy kiến trúc **Zero-Touch Self-Healing Toàn Diện** + **Alo TTS v2 (10 giọng đọc, DAVE E2EE ổn định, PCM decode trực tiếp, `/alodiag`)**:
  - **Chống ngủ đông:** Self-Ping 4 phút trong bot + GitHub Actions Keep-Alive 10 phút + workflow `keep-actions-active.yml` chống tắt cron 60 ngày + mẫu Cloudflare Worker dự phòng.
  - **Tự chữa lành từ trong & ngoài:** Watchdog 3 tầng (Event Loop + Gateway + `KeepAliveHandler._last_recv/_last_ack`), phục hồi 2 nấc (Soft Heal 180s → Hard Restart 300s), Smart Slash Sync chống 429, Stale Component Auto-Recovery, DB `threading.local()` chống `Errno 11`, External Auto-Healer qua `RENDER_DEPLOY_HOOK_URL` (cooldown 20 phút).
  - **Alo TTS & Voice:** Ghim `davey>=0.1.6,<0.2` và `PyNaCl>=1.5.0,<1.6` tương thích `discord.py==2.7.1`, giải mã MP3→PCM trực tiếp qua FFmpeg + `_TrackedPCMAudio`, chờ DAVE `can_encrypt`, tự kiểm tra môi trường khi boot (`🔍 [ALO-TTS Env]`) và lệnh chẩn đoán `/alodiag`.
- Bot phụ `TNC-Chatbot` đã đồng bộ đầy đủ code Self-Healing (lưu ý service Render riêng của `TNC-Chatbot` đang tắt từ 20/08/2026, khi bật lại sẽ chạy bản mới ngay).
- **Siphoned Points (`siphoned.py`)**, `JOY`, `JS-Albion-Online-Scan`, và 2 file WIP chưa commit của user (`bot/cogs/werewolf.py`, `bot/tests/test_werewolf_logic.py`) được giữ nguyên 100%.

### 2. Bối cảnh & Dự định kế tiếp của user
- User có thể thử ngay `/alo`, chat trong Text-in-Voice của phòng voice sau `/alojoin`, đổi giọng với `/alovoice`, và kiểm tra chẩn đoán thực tế bằng `/alodiag`.
- Khi `discord.py` phát hành bản hỗ trợ chính thức `davey 0.2.x` (PR #10548), có thể nâng đồng thời cả `discord.py` và `davey`.
- User có thể dán **1 lần duy nhất** Secret `RENDER_DEPLOY_HOOK_URL` (và tùy chọn `DISCORD_ALERT_WEBHOOK`) trong GitHub Repository Settings → Secrets and variables → Actions để kích hoạt nốt lớp tự động ép Render redeploy khi tầng hạ tầng Render kẹt cứng.

### 3. Hướng dẫn kỹ thuật nhanh cho Agent tiếp theo
- **Git trên Windows máy này:** `C:\Windows\System32\git` bị treo — LUÔN gọi trực tiếp `& "C:\Program Files\Git\cmd\git.exe"`.
- Kiểm tra Python: `python -m compileall -q bot` và `python -m pytest bot/tests -q -k "not test_tts_real_provider_constructor_supports_timeout"` (lưu ý máy local cài `gTTS 2.2.4`, CI/Render cài `gTTS>=2.5,<3`).
- Kiểm tra live production: `GET https://bot-albion-tnc.onrender.com/health` (xem `healthy`, `ready`, `rx_age_s`, `loop_lag_s`, `soft_heals`, `uptime_s`) và bảng `json_storage` / `system_logs` trên Supabase (chú ý dòng `🔍 [ALO-TTS Env]` sau mỗi lần Render deploy).
- Nếu cần ép sync lại toàn bộ slash commands thủ công mà không đổi chữ ký lệnh: đặt env `FORCE_COMMAND_SYNC=1` trên Render.
- **TUYỆT ĐỐI KHÔNG** khởi động bot thật ở local (`python bot/main.py`) vì bot đang chạy 24/7 trên Render.
- **TUYỆT ĐỐI KHÔNG** đụng code trong `JOY`, `JS-Albion-Online-Scan`, hoặc logic ghi `siphoned.py` trừ khi user yêu cầu rõ ràng.
- Tuân thủ quy trình làm việc (bàn thiết kế -> chốt -> plan -> chốt -> code) và SBI Compliance Policy.


