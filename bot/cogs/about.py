import discord
from discord import app_commands
from discord.ext import commands

# ==============================================================================
# GIỚI THIỆU BOT
# ==============================================================================
WEBSITE_URL = "https://bot-albion-tnc.onrender.com/"

# ==============================================================================
# LƯU Ý CHO DEV/AI: Mỗi khi code thêm tính năng/lệnh mới, BẮT BUỘC phải 
# cập nhật danh sách FEATURE_FIELDS này để lệnh /aboutme luôn chính xác.
# ==============================================================================
FEATURE_FIELDS = [
    (
        "💎 Siphoned Points",
        "`/spupdate` (cập nhật log siphoned)\n"
        "`/spcheck` (xem bảng xếp hạng tổng tích lũy)\n"
        "`/sphistory` (lịch sử đóng góp của 1 thành viên)\n"
        "`/sptop` (bảng xếp hạng theo thời gian)\n"
        "`/splog` (audit log upload — Officer)\n"
        "`/spexport` (xuất file dữ liệu SP — Officer)\n"
        "`/addsp` (cộng điểm tay — Officer)\n"
        "`/removesp` (trừ điểm tay — Officer)\n"
        "`/removesprole` (xóa thành viên khỏi bảng — Officer)\n"
        "`/resetsp` (reset toàn bộ bảng — Officer)",
    ),
    (
        "⚔️ Massing",
        "`/massing` (tạo party PVP/PVE)\n"
        "`/massing_cta` (tạo nhanh party CTA 19 slot kèm guide build)\n"
        "`/masstemplatelist` (xem danh sách template)\n"
        "`/masstemplatedelete` (xóa template — Officer)",
    ),
    (
        "🛡️ GuildCheck",
        "`/guildconfig` (cấu hình GuildCheck, kênh log, role khách, bật tự động gỡ role — Officer)\n"
        "`/guildcheck` (tra cứu nhanh 1 IGN có trong guild không)\n"
        "`/guildmembers` (danh sách thành viên in-game & phân trang Fame)\n"
        "`/guildaudit` (đối soát thành viên In-game vs Discord — Officer)\n"
        "`/guildwhitelist` (quản lý danh sách IGN bỏ qua khi audit — Officer)\n"
        "`/newmembers [days]` (liệt kê thành viên mới vào guild trong N ngày — dùng Discord API, 0đ)\n"
        "`/registertnc <region> <ign> [@member]` (đăng ký IGN Albion; Officer đăng ký hộ bằng @member)\n"
        "`/unregistertnc [@member]` (xóa đăng ký IGN; Officer xóa hộ bằng @member)\n"
        "`/registerlist` (xem danh sách đăng ký IGN phân trang trực quan — Officer)\n"
        "`/forcestrip` (quét tổng thể in-game vs Discord, tự động gỡ role người đã out — Officer)",
    ),
    (
        "🔊 Alo (TTS)",
        "`/alojoin` (bot vào voice)\n"
        "`/aloleave` (bot rời voice)\n"
        "`/alonametoggle` (bật/tắt đọc tên người gửi)\n"
        "`/alo` (gửi TTS vào voice chỉ định)\n"
        "`/aloconfig` (cấu hình auto-rejoin — Officer)\n"
        "`/alomute` (tắt tiếng tạm thời)\n"
        "`/alounmute` (bật tiếng lại)",
    ),
    (
        "💰 Core-Bank",
        "`/coresetup` (cài đặt kênh — Officer)\n"
        "`/coreadd` (thêm emoji core — Officer)\n"
        "`/coreremove` (xóa emoji core — Officer)\n"
        "`/coreautoreact` (bật/tắt auto-react — Officer)\n"
        "`/corelist` (xem danh sách core)",
    ),
    (
        "🧠 AI Chatbot",
        "🤖 Bot AI chạy trên **bot riêng** — tag bot AI trong kênh để chat\n"
        "Xoay vòng Ollama/Gemini/OpenRouter, hỗ trợ vision, tóm tắt kênh, RAG library\n"
        "⚡ Failover 8 step, cache tóm tắt 10p, timeout 6s — phản hồi nhanh, 0đ",
    ),
    (
        "👋 Onboarding",
        "`/recuibot post_panel` (gửi bảng nộp đơn apply kèm nút Modal — Officer)\n"
        "`/recuibot setup_channels` (tạo bộ kênh tiếp đón — Officer)\n"
        "`/recuibot set_apply_channel` (chọn kênh apply — Officer)\n"
        "`/recuibot setup_roles` (cài đặt role — Officer)\n"
        "`/recuibot toggle` (bật/tắt tính năng Onboarding — Officer)\n"
        "`/recuibot list` (xem cấu hình & đơn chờ duyệt — Officer)",
    ),
    (
        "🕒 UTC Clock",
        "Đồng hồ giờ UTC thời gian thực trên Trạng thái Bot & bảng Embed (0 Audit Log)\n"
        "`/utcclock panel` (đặt bảng đồng hồ vào kênh — Officer)\n"
        "`/utcclock remove` (dừng bảng đồng hồ — Officer)\n"
        "`/utcclock presence` (bật/tắt đồng hồ trên Trạng thái Bot — Officer)\n"
        "`/utcclock status` (xem trạng thái đồng hồ)",
    ),
    (
        "🎯 Objective Ping",
        "Bảng 10 nút báo Objective BZ (chọn kích cỡ / phẩm chất / Tier 4.4–8.4), tự đổi **Object đã mở**\n"
        "`/objping setup` (đặt bảng nút 1 kênh Sticky hoặc tách 2 kênh — Officer)\n"
        "`/objping config` (đổi kênh ping / role tag — Officer)\n"
        "`/objping status` (xem cấu hình hiện tại)",
    ),
    (
        "📰 SBI Announcements (Dịch tự động)",
        "Tự động dịch thông báo từ kênh SBI sang tiếng Việt (giữ nguyên thuật ngữ Albion) & tạo Thread\n"
        "`/sbi_dich_lai <tin_nhan>` (dịch lại 1 bài bằng ID/Link — Officer)\n"
        "`/sbi_config` (thêm/xóa kênh theo dõi, role ping, bật/tắt — Officer)\n"
        "`/sbi_status` (xem trạng thái & danh sách kênh)\n"
        "Chuột phải tin nhắn → **Apps → Dịch sang tiếng Việt** (Officer)",
    ),
    (
        "📮 Confession & Khiếu nại Ẩn Danh",
        "Đăng bài, comment & trả lời lồng nhau ẩn danh 100% trên Forum Channel (như Facebook Page)\n"
        "`/confess` (đăng bài ẩn danh, hỗ trợ đính kèm ảnh từ máy)\n"
        "`/cfs_reply` (comment/reply ẩn danh kèm ảnh trong bài viết)\n"
        "`/cfs_setup` (cấu hình Forum, bảng nút, cooldown, khóa chat thường — Officer)",
    ),
    (
        "🧪 TNC LAB (Preview Sandbox)",
        "Khu vực thử nghiệm ẩn cho Officer: Components V2 + Infographic PNG, Discord Activity Mini-App, Linked Roles\n"
        "`/tnclab setup` (tạo Category ẩn & 3 kênh preview — Officer)\n"
        "`/tnclab post_v2` | `/tnclab post_activity` | `/tnclab post_linked_roles` (gửi panel test — Officer)\n"
        "`/tnclab cleanup` (dọn gọn 3 kênh thử nghiệm — Officer)",
    ),
]


class AboutCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="aboutme", description="Giới thiệu về TNC Manager Bot")
    async def aboutme_cmd(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="🛡️ TNC Manager",
            description=(
                "Bot quản lý Guild **TNC** trong Albion Online.\n\n"
                "🏆 **Credits & Tác giả:**\n"
                "🔹 **N4MDZ4I**: Phát triển nền tảng và các tính năng cốt lõi (Massing, Siphoned...)\n"
                "🔹 **Kudo2ten**: Phát triển mảng Chat AI\n"
                "🔹 **Twot**: Tối ưu & hoàn thiện hệ thống\n\n"
                f"🌐 [Trang giới thiệu]({WEBSITE_URL})"
            ),
            color=0x3498db,
        )
        for name, value in FEATURE_FIELDS:
            embed.add_field(name=name, value=value, inline=False)
            

        if interaction.guild and interaction.guild.icon:
            embed.set_thumbnail(url=interaction.guild.icon.url)
        elif self.bot.user:
            embed.set_thumbnail(url=self.bot.user.display_avatar.url)
            
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(AboutCog(bot))
