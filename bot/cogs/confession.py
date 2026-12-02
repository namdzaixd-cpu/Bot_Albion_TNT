import asyncio
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.config import STORAGE_DIR
from core.permissions import is_officer
from core.storage import load_json_async, save_json_async

logger = logging.getLogger("bot.confession")

CONFIG_FILE = os.path.join(STORAGE_DIR, "tnc_confession_v1.json")
MAX_TRACKED_POSTS = 500
DEFAULT_COOLDOWN_SECONDS = 300
OWNER_ALIAS = "👤 Chủ thớt"

CATEGORIES: dict[str, dict] = {
    "gop_y": {
        "label": "Góp ý",
        "emoji": "💬",
        "color": 0x3498DB,
        "button_style": discord.ButtonStyle.primary,
        "tag_keywords": ("góp ý", "gop y", "feedback", "suggestion"),
    },
    "khieu_nai": {
        "label": "Khiếu nại",
        "emoji": "⚠️",
        "color": 0xE74C3C,
        "button_style": discord.ButtonStyle.danger,
        "tag_keywords": ("khiếu nại", "khieu nai", "tố cáo", "to cao", "report", "complaint"),
    },
    "tam_su": {
        "label": "Tâm sự",
        "emoji": "💭",
        "color": 0x9B59B6,
        "button_style": discord.ButtonStyle.secondary,
        "tag_keywords": ("tâm sự", "tam su", "confession", "cfs"),
    },
}

CFS_NUM_RE = re.compile(r"(\d+)")


def _default_config() -> dict:
    return {
        "enabled": True,
        "owner_id": None,
        "forum_channel_id": None,
        "panel_channel_id": None,
        "panel_message_id": None,
        "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
        "next_number": 1,
        "posts": {},
    }


def get_owner_id(cfg: dict) -> Optional[int]:
    """Lấy Discord User ID duy nhất được quyền xem danh tính (ưu tiên ENV, sau đó Storage)."""
    env_val = os.getenv("CONFESSION_OWNER_ID", "").strip()
    if env_val.isdigit():
        return int(env_val)
    raw = cfg.get("owner_id") if isinstance(cfg, dict) else None
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def is_confession_owner(user_id: int, cfg: dict) -> bool:
    """Chỉ duy nhất Owner ID được trả về True — mọi Officer/GM/Admin khác đều False."""
    owner_id = get_owner_id(cfg)
    return owner_id is not None and int(user_id) == int(owner_id)


def sanitize_image_url(raw: Optional[str]) -> Optional[str]:
    """Chỉ chấp nhận URL ảnh http/https hợp lệ."""
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("https://") or text.startswith("http://"):
        return text
    return None


def parse_cfs_number(raw: str) -> Optional[int]:
    """Parse '1', '001', '#CFS-001', 'cfs 12' -> int."""
    m = CFS_NUM_RE.search(raw or "")
    if not m:
        return None
    val = int(m.group(1))
    return val if val > 0 else None


def get_or_assign_alias(post: dict, user_id: int) -> str:
    """Cấp hoặc lấy lại biệt danh ẩn danh cố định cho user trong phạm vi 1 bài viết."""
    uid_str = str(user_id)
    aliases = post.setdefault("aliases", {})
    if uid_str in aliases:
        return aliases[uid_str]

    if int(post.get("author_id", 0)) == int(user_id):
        aliases[uid_str] = OWNER_ALIAS
        return OWNER_ALIAS

    idx = int(post.get("next_anon_index", 1))
    alias = f"🎭 Ẩn danh #{idx}"
    aliases[uid_str] = alias
    post["next_anon_index"] = idx + 1
    return alias


def match_forum_tags(forum_channel: discord.ForumChannel, category_key: str) -> list[discord.ForumTag]:
    """Tự động khớp Forum Tag có sẵn theo loại bài (Góp ý / Khiếu nại / Tâm sự)."""
    cat = CATEGORIES.get(category_key)
    if not cat:
        return []
    available = getattr(forum_channel, "available_tags", None) or []
    keywords = cat["tag_keywords"]
    for tag in available:
        name_lower = (getattr(tag, "name", "") or "").lower()
        if any(kw in name_lower for kw in keywords):
            return [tag]
    return []


def build_panel_embed() -> discord.Embed:
    embed = discord.Embed(
        title="📮 HÒM THƯ CONFESSION — GÓP Ý & KHIẾU NẠI ẨN DANH",
        description=(
            "Nơi thành viên tự do đóng góp ý kiến, khiếu nại hoặc chia sẻ tâm sự **ẩn danh 100%**.\n\n"
            "• Chọn một nút bên dưới để mở biểu mẫu gửi bài ẩn danh (đăng thẳng lên diễn đàn).\n"
            "• Hoặc dùng lệnh `/confess` ở bất kỳ đâu nếu muốn **đính kèm trực tiếp ảnh từ máy**.\n"
            "• Bên trong mỗi bài viết, mọi người đều có thể bấm **`💬 Comment ẩn danh`** hoặc "
            "**`↩️ Trả lời`** từng bình luận mà không lộ danh tính.\n"
            "• Nghiêm cấm spam, công kích cá nhân vô căn cứ hoặc phá hoại Guild."
        ),
        color=0x5865F2,
    )
    embed.set_footer(text="🔒 Danh tính của bạn được ẩn hoàn toàn trước toàn bộ thành viên và Officer.")
    return embed


def build_post_embed(
    cfs_number: int,
    category_key: str,
    title: str,
    content: str,
    *,
    image_url: Optional[str] = None,
    attachment_filename: Optional[str] = None,
) -> discord.Embed:
    cat = CATEGORIES.get(category_key, CATEGORIES["gop_y"])
    embed = discord.Embed(
        title=f"#CFS-{cfs_number:03d} | {cat['emoji']} {cat['label']} — {title}",
        description=content[:4000],
        color=cat["color"],
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_footer(text=f"{OWNER_ALIAS} • Dùng nút bên dưới để bình luận ẩn danh")
    if attachment_filename:
        embed.set_image(url=f"attachment://{attachment_filename}")
    elif image_url:
        embed.set_image(url=image_url)
    return embed


def build_comment_embed(
    alias: str,
    content: str,
    *,
    reply_to_alias: Optional[str] = None,
    image_url: Optional[str] = None,
    attachment_filename: Optional[str] = None,
) -> discord.Embed:
    is_op = alias == OWNER_ALIAS
    color = 0xF1C40F if is_op else 0x5865F2
    header = f"> ↩️ Trả lời **{reply_to_alias}**\n\n" if reply_to_alias else ""
    embed = discord.Embed(
        description=(header + content)[:4000],
        color=color,
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_author(name=alias)
    if attachment_filename:
        embed.set_image(url=f"attachment://{attachment_filename}")
    elif image_url:
        embed.set_image(url=image_url)
    return embed


def build_identity_embed(thread_id: str, post: dict) -> discord.Embed:
    """Tạo bảng tra cứu danh tính chi tiết — CHỈ hiển thị cho OWNER_ID."""
    cfs_num = int(post.get("cfs_number", 0))
    cat = CATEGORIES.get(post.get("category", "gop_y"), CATEGORIES["gop_y"])
    author_id = post.get("author_id")

    embed = discord.Embed(
        title=f"🔍 Hồ sơ danh tính — #CFS-{cfs_num:03d}",
        description=f"**Tiêu đề:** {post.get('title', 'N/A')}\n**Loại:** {cat['emoji']} {cat['label']}",
        color=0x2ECC71,
    )
    embed.add_field(
        name="👤 Tác giả bài viết (Chủ thớt)",
        value=f"<@{author_id}> (`{author_id}`)",
        inline=False,
    )

    aliases = post.get("aliases") or {}
    participant_lines = []
    for uid, alias in aliases.items():
        if str(uid) == str(author_id):
            continue
        participant_lines.append(f"• **{alias}** → <@{uid}> (`{uid}`)")

    embed.add_field(
        name=f"🎭 Người tham gia bình luận ẩn danh ({len(participant_lines)})",
        value="\n".join(participant_lines[:25]) if participant_lines else "Chưa có bình luận ẩn danh nào.",
        inline=False,
    )
    embed.set_footer(text=f"Thread ID: {thread_id} • Tuyệt mật — Chỉ mình bạn thấy")
    return embed


# ==============================================================================
# MODALS
# ==============================================================================
class ConfessionModal(discord.ui.Modal):
    def __init__(self, cog: "ConfessionCog", category_key: str):
        cat = CATEGORIES.get(category_key, CATEGORIES["gop_y"])
        super().__init__(title=f"{cat['emoji']} Gửi {cat['label']} Ẩn Danh")
        self.cog = cog
        self.category_key = category_key

        self.title_input = discord.ui.TextInput(
            label="Tiêu đề bài viết",
            placeholder="Nhập tiêu đề ngắn gọn (tối đa 80 ký tự)...",
            max_length=80,
            required=True,
        )
        self.content_input = discord.ui.TextInput(
            label="Nội dung chi tiết",
            style=discord.TextStyle.paragraph,
            placeholder="Viết góp ý, khiếu nại hoặc tâm sự của bạn tại đây (hoàn toàn ẩn danh)...",
            max_length=3500,
            required=True,
        )
        self.image_input = discord.ui.TextInput(
            label="Link ảnh đính kèm (tùy chọn)",
            placeholder="Dán link ảnh https://... (hoặc dùng lệnh /confess để up file trực tiếp)",
            max_length=400,
            required=False,
        )
        self.add_item(self.title_input)
        self.add_item(self.content_input)
        self.add_item(self.image_input)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        ok, msg = await self.cog.create_confession_post(
            interaction=interaction,
            category_key=self.category_key,
            title=self.title_input.value.strip(),
            content=self.content_input.value.strip(),
            image_url=sanitize_image_url(self.image_input.value),
        )
        await interaction.edit_original_response(content=msg)


class ConfessionReplyModal(discord.ui.Modal):
    def __init__(
        self,
        cog: "ConfessionCog",
        *,
        reply_to_message: Optional[discord.Message] = None,
        reply_to_alias: Optional[str] = None,
    ):
        modal_title = f"Trả lời {reply_to_alias}"[:45] if reply_to_alias else "Bình luận ẩn danh"
        super().__init__(title=modal_title)
        self.cog = cog
        self.reply_to_message = reply_to_message

        self.content_input = discord.ui.TextInput(
            label="Nội dung bình luận ẩn danh",
            style=discord.TextStyle.paragraph,
            placeholder="Nhập bình luận của bạn (sẽ được đăng ẩn danh)...",
            max_length=3500,
            required=True,
        )
        self.image_input = discord.ui.TextInput(
            label="Link ảnh đính kèm (tùy chọn)",
            placeholder="Dán link ảnh https://... (hoặc dùng /cfs_reply để up file trực tiếp)",
            max_length=400,
            required=False,
        )
        self.add_item(self.content_input)
        self.add_item(self.image_input)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        _, msg = await self.cog.create_anonymous_comment(
            interaction=interaction,
            content=self.content_input.value.strip(),
            reply_to_message=self.reply_to_message,
            image_url=sanitize_image_url(self.image_input.value),
        )
        await interaction.edit_original_response(content=msg)


# ==============================================================================
# PERSISTENT VIEWS (0 RAM LEAK — RESTART SAFE)
# ==============================================================================
class ConfessionPanelView(discord.ui.View):
    def __init__(self, cog: "ConfessionCog"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Góp ý ẩn danh",
        emoji="💬",
        style=discord.ButtonStyle.primary,
        custom_id="cfs:panel:gop_y",
    )
    async def btn_gop_y(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.send_modal(ConfessionModal(self.cog, "gop_y"))

    @discord.ui.button(
        label="Khiếu nại ẩn danh",
        emoji="⚠️",
        style=discord.ButtonStyle.danger,
        custom_id="cfs:panel:khieu_nai",
    )
    async def btn_khieu_nai(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.send_modal(ConfessionModal(self.cog, "khieu_nai"))

    @discord.ui.button(
        label="Tâm sự ẩn danh",
        emoji="💭",
        style=discord.ButtonStyle.secondary,
        custom_id="cfs:panel:tam_su",
    )
    async def btn_tam_su(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.send_modal(ConfessionModal(self.cog, "tam_su"))


class ConfessionPostView(discord.ui.View):
    def __init__(self, cog: "ConfessionCog"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Comment ẩn danh",
        emoji="💬",
        style=discord.ButtonStyle.primary,
        custom_id="cfs:post:comment",
    )
    async def btn_comment(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.send_modal(ConfessionReplyModal(self.cog))

    @discord.ui.button(
        label="Xóa bài",
        emoji="🗑️",
        style=discord.ButtonStyle.danger,
        custom_id="cfs:post:delete",
    )
    async def btn_delete_post(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self.cog.handle_delete_post(interaction)

    @discord.ui.button(
        label="Soi danh tính",
        emoji="🔍",
        style=discord.ButtonStyle.secondary,
        custom_id="cfs:post:inspect",
    )
    async def btn_inspect(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self.cog.handle_inspect_post(interaction)


class ConfessionCommentView(discord.ui.View):
    def __init__(self, cog: "ConfessionCog"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Trả lời",
        emoji="↩️",
        style=discord.ButtonStyle.secondary,
        custom_id="cfs:comment:reply",
    )
    async def btn_reply(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self.cog.open_reply_to_comment_modal(interaction)

    @discord.ui.button(
        label="Xóa",
        emoji="🗑️",
        style=discord.ButtonStyle.secondary,
        custom_id="cfs:comment:delete",
    )
    async def btn_delete_comment(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self.cog.handle_delete_comment(interaction)


# ==============================================================================
# COG CHÍNH
# ==============================================================================
class ConfessionCog(commands.Cog):
    """Hệ thống Confession, Góp ý & Khiếu nại ẩn danh trên Forum Channel."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()
        self._post_cooldowns: dict[int, float] = {}

    async def cog_load(self):
        self.bot.add_view(ConfessionPanelView(self))
        self.bot.add_view(ConfessionPostView(self))
        self.bot.add_view(ConfessionCommentView(self))

    async def _load_config(self) -> dict:
        try:
            cfg = await load_json_async(CONFIG_FILE, _default_config)
        except Exception as exc:  # noqa: BLE001 — CI-safe fallback
            logger.error("Không thể tải cấu hình Confession: %s", exc)
            return _default_config()
        if not isinstance(cfg, dict):
            return _default_config()
        defaults = _default_config()
        for k, v in defaults.items():
            cfg.setdefault(k, v)
        return cfg

    async def _save_config(self, cfg: dict):
        posts = cfg.get("posts") or {}
        if len(posts) > MAX_TRACKED_POSTS:
            keys_to_keep = list(posts.keys())[-MAX_TRACKED_POSTS:]
            cfg["posts"] = {k: posts[k] for k in keys_to_keep}
        await save_json_async(cfg, CONFIG_FILE)

    async def _send_dm_safe(self, user_id: int, embed: discord.Embed):
        """Gửi DM an toàn, không bao giờ làm sập luồng chính nếu user khóa DM."""
        try:
            user = self.bot.get_user(user_id)
            if user is None:
                user = await self.bot.fetch_user(user_id)
            if user is not None:
                await user.send(embed=embed)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Không thể gửi DM cho user %s: %s", user_id, exc)

    async def _notify_owner_dm(
        self,
        cfg: dict,
        *,
        event_label: str,
        cfs_number: int,
        author: discord.abc.User,
        alias: str,
        content: str,
        jump_url: str,
        extra_info: Optional[str] = None,
    ):
        owner_id = get_owner_id(cfg)
        if not owner_id:
            return
        embed = discord.Embed(
            title=f"🕵️ [LOG MẬT] {event_label} — #CFS-{cfs_number:03d}",
            description=(content[:1200] + "…") if len(content) > 1200 else content,
            color=0xE67E22,
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Người gửi thật", value=f"{author.mention} (`{author}` | ID: `{author.id}`)", inline=False)
        embed.add_field(name="Biệt danh hiển thị", value=alias, inline=True)
        embed.add_field(name="Liên kết", value=f"[Mở bài viết]({jump_url})", inline=True)
        if extra_info:
            embed.add_field(name="Chi tiết", value=extra_info, inline=False)
        await self._send_dm_safe(owner_id, embed)

    async def _notify_participant_dm(
        self,
        target_user_id: int,
        sender_user_id: int,
        *,
        cfs_number: int,
        sender_alias: str,
        content: str,
        jump_url: str,
        is_reply_to_comment: bool,
    ):
        """Thông báo DM cho Chủ thớt / người được reply (tuyệt đối giữ bí mật người gửi)."""
        if int(target_user_id) == int(sender_user_id):
            return
        action_text = (
            f"Bình luận của bạn trong **#CFS-{cfs_number:03d}** vừa có phản hồi ẩn danh từ **{sender_alias}**"
            if is_reply_to_comment
            else f"Bài viết **#CFS-{cfs_number:03d}** của bạn vừa có bình luận ẩn danh từ **{sender_alias}**"
        )
        preview = (content[:400] + "…") if len(content) > 400 else content
        embed = discord.Embed(
            title=f"🔔 Thông báo ẩn danh — #CFS-{cfs_number:03d}",
            description=f"{action_text}:\n\n> {preview}\n\n👉 [Xem & Trả lời ẩn danh]({jump_url})",
            color=0x5865F2,
            timestamp=datetime.now(timezone.utc),
        )
        await self._send_dm_safe(target_user_id, embed)

    # ==========================================================================
    # NGHIỆP VỤ ĐĂNG BÀI & BÌNH LUẬN ẨN DANH
    # ==========================================================================
    async def create_confession_post(
        self,
        *,
        interaction: discord.Interaction,
        category_key: str,
        title: str,
        content: str,
        image_url: Optional[str] = None,
        attachment: Optional[discord.Attachment] = None,
    ) -> tuple[bool, str]:
        cfg = await self._load_config()
        if not cfg.get("enabled", True):
            return False, "❌ Hệ thống Confession hiện đang tạm tắt."

        forum_id = cfg.get("forum_channel_id")
        if not forum_id:
            return False, "❌ Chưa cấu hình kênh Forum Confession (dùng `/cfs_setup`)."

        guild = interaction.guild
        forum = guild.get_channel(int(forum_id)) if guild else None
        if not isinstance(forum, discord.ForumChannel):
            return False, "❌ Không tìm thấy kênh Forum Confession hợp lệ."

        # Kiểm tra cooldown chống spam
        cooldown = int(cfg.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS) or 0)
        now = time.monotonic()
        if cooldown > 0 and not is_confession_owner(interaction.user.id, cfg):
            last_ts = self._post_cooldowns.get(interaction.user.id, 0.0)
            wait_left = int(cooldown - (now - last_ts))
            if wait_left > 0:
                return False, f"⏳ Bạn vừa gửi bài gần đây. Vui lòng chờ **{wait_left} giây** nữa nhé."

        upload_file: Optional[discord.File] = None
        attachment_filename: Optional[str] = None
        if attachment is not None:
            try:
                upload_file = await attachment.to_file()
                attachment_filename = upload_file.filename
            except Exception as exc:
                logger.warning("Không thể tải file đính kèm confession: %s", exc)
                return False, "❌ Không thể xử lý file đính kèm. Vui lòng thử ảnh nhẹ hơn."

        async with self._lock:
            cfg = await self._load_config()
            cfs_number = int(cfg.get("next_number", 1))
            cat = CATEGORIES.get(category_key, CATEGORIES["gop_y"])
            thread_name = f"#CFS-{cfs_number:03d} | {cat['emoji']} {title}"
            if len(thread_name) > 100:
                thread_name = thread_name[:99].rstrip() + "…"

            embed = build_post_embed(
                cfs_number,
                category_key,
                title,
                content,
                image_url=image_url,
                attachment_filename=attachment_filename,
            )
            tags = match_forum_tags(forum, category_key)

            kwargs: dict = {
                "name": thread_name,
                "embed": embed,
                "view": ConfessionPostView(self),
                "allowed_mentions": discord.AllowedMentions.none(),
            }
            if tags:
                kwargs["applied_tags"] = tags
            if upload_file is not None:
                kwargs["file"] = upload_file

            try:
                created = await forum.create_thread(**kwargs)
            except discord.HTTPException as exc:
                logger.error("Lỗi tạo Forum Post confession: %s", exc)
                return False, f"❌ Không thể đăng bài lên Forum (kiểm tra quyền Bot): `{exc}`"

            thread = created.thread
            starter_msg = created.message

            cfg["next_number"] = cfs_number + 1
            cfg.setdefault("posts", {})[str(thread.id)] = {
                "cfs_number": cfs_number,
                "category": category_key,
                "title": title,
                "author_id": interaction.user.id,
                "starter_message_id": starter_msg.id if starter_msg else None,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "aliases": {str(interaction.user.id): OWNER_ALIAS},
                "next_anon_index": 1,
                "comments": {},
            }
            await self._save_config(cfg)
            self._post_cooldowns[interaction.user.id] = time.monotonic()

        # Cách B: Báo DM âm thầm cho duy nhất Owner ID
        await self._notify_owner_dm(
            cfg,
            event_label="Bài viết ẩn danh mới",
            cfs_number=cfs_number,
            author=interaction.user,
            alias=OWNER_ALIAS,
            content=f"**{title}**\n{content}",
            jump_url=thread.jump_url,
            extra_info=f"Phân loại: {cat['emoji']} {cat['label']}",
        )

        return True, f"✅ Đã đăng ẩn danh thành công: {thread.mention} (`#CFS-{cfs_number:03d}`)!"

    async def create_anonymous_comment(
        self,
        *,
        interaction: discord.Interaction,
        content: str,
        reply_to_message: Optional[discord.Message] = None,
        image_url: Optional[str] = None,
        attachment: Optional[discord.Attachment] = None,
    ) -> tuple[bool, str]:
        channel = interaction.channel
        if not isinstance(channel, discord.Thread):
            return False, "❌ Lệnh/nút này chỉ hoạt động bên trong một bài viết Confession."

        upload_file: Optional[discord.File] = None
        attachment_filename: Optional[str] = None
        if attachment is not None:
            try:
                upload_file = await attachment.to_file()
                attachment_filename = upload_file.filename
            except Exception as exc:
                logger.warning("Không thể tải file đính kèm comment: %s", exc)
                return False, "❌ Không thể xử lý file đính kèm."

        async with self._lock:
            cfg = await self._load_config()
            post = (cfg.get("posts") or {}).get(str(channel.id))
            if not post:
                return False, "❌ Bài viết này không nằm trong dữ liệu Confession."

            alias = get_or_assign_alias(post, interaction.user.id)
            reply_to_alias: Optional[str] = None
            reply_target_author_id: Optional[int] = None
            reply_to_msg_id: Optional[int] = None

            if reply_to_message is not None:
                reply_to_msg_id = reply_to_message.id
                target_comment = (post.get("comments") or {}).get(str(reply_to_message.id))
                if target_comment:
                    reply_to_alias = target_comment.get("alias")
                    reply_target_author_id = target_comment.get("author_id")
                else:
                    reply_to_alias = OWNER_ALIAS
                    reply_target_author_id = post.get("author_id")

            embed = build_comment_embed(
                alias,
                content,
                reply_to_alias=reply_to_alias,
                image_url=image_url,
                attachment_filename=attachment_filename,
            )

            send_kwargs: dict = {
                "embed": embed,
                "view": ConfessionCommentView(self),
                "allowed_mentions": discord.AllowedMentions.none(),
            }
            if reply_to_message is not None:
                send_kwargs["reference"] = reply_to_message
                send_kwargs["mention_author"] = False
            if upload_file is not None:
                send_kwargs["file"] = upload_file

            try:
                sent_msg = await channel.send(**send_kwargs)
            except discord.HTTPException as exc:
                logger.error("Lỗi gửi bình luận ẩn danh: %s", exc)
                return False, f"❌ Không thể gửi bình luận: `{exc}`"

            post.setdefault("comments", {})[str(sent_msg.id)] = {
                "author_id": interaction.user.id,
                "alias": alias,
                "reply_to_msg_id": reply_to_msg_id,
                "deleted": False,
            }
            await self._save_config(cfg)
            cfs_number = int(post.get("cfs_number", 0))
            post_author_id = int(post.get("author_id", 0))

        # Cách B: Báo DM danh tính thật cho duy nhất Owner ID
        await self._notify_owner_dm(
            cfg,
            event_label=f"Trả lời {reply_to_alias}" if reply_to_alias else "Bình luận ẩn danh mới",
            cfs_number=cfs_number,
            author=interaction.user,
            alias=alias,
            content=content,
            jump_url=sent_msg.jump_url,
        )

        # Thông báo chuông ẩn danh cho người được Reply hoặc Chủ thớt (giấu danh tính người gửi)
        notified_ids: set[int] = set()
        if reply_target_author_id:
            notified_ids.add(int(reply_target_author_id))
            await self._notify_participant_dm(
                int(reply_target_author_id),
                interaction.user.id,
                cfs_number=cfs_number,
                sender_alias=alias,
                content=content,
                jump_url=sent_msg.jump_url,
                is_reply_to_comment=True,
            )
        if post_author_id and post_author_id not in notified_ids:
            await self._notify_participant_dm(
                post_author_id,
                interaction.user.id,
                cfs_number=cfs_number,
                sender_alias=alias,
                content=content,
                jump_url=sent_msg.jump_url,
                is_reply_to_comment=False,
            )

        return True, f"✅ Đã gửi bình luận ẩn danh với tên **{alias}**!"

    # ==========================================================================
    # XỬ LÝ NÚT BẤM TRÊN BÀI VIẾT & BÌNH LUẬN
    # ==========================================================================
    async def open_reply_to_comment_modal(self, interaction: discord.Interaction):
        cfg = await self._load_config()
        post = (cfg.get("posts") or {}).get(str(interaction.channel_id))
        reply_alias = None
        if post and interaction.message:
            comment = (post.get("comments") or {}).get(str(interaction.message.id))
            if comment:
                reply_alias = comment.get("alias")
        await interaction.response.send_modal(
            ConfessionReplyModal(self, reply_to_message=interaction.message, reply_to_alias=reply_alias)
        )

    async def handle_inspect_post(self, interaction: discord.Interaction):
        """Cách A: Tra cứu danh tính ngay dưới bài viết — CHỈ OWNER_ID."""
        cfg = await self._load_config()
        if not is_confession_owner(interaction.user.id, cfg):
            return await interaction.response.send_message(
                "🔒 Chỉ duy nhất Chủ sở hữu tối cao mới có quyền xem danh tính ẩn danh!",
                ephemeral=True,
            )

        thread_id = str(interaction.channel_id)
        post = (cfg.get("posts") or {}).get(thread_id)
        if not post:
            return await interaction.response.send_message(
                "❌ Không tìm thấy dữ liệu cho bài viết này.", ephemeral=True
            )

        embed = build_identity_embed(thread_id, post)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def handle_delete_post(self, interaction: discord.Interaction):
        """Cho phép Chủ thớt (hoặc Owner ID) tự xóa bài đăng ẩn danh của mình."""
        cfg = await self._load_config()
        thread_id = str(interaction.channel_id)
        post = (cfg.get("posts") or {}).get(thread_id)
        if not post:
            return await interaction.response.send_message("❌ Không tìm thấy dữ liệu bài viết.", ephemeral=True)

        is_author = int(post.get("author_id", 0)) == interaction.user.id
        if not (is_author or is_confession_owner(interaction.user.id, cfg)):
            return await interaction.response.send_message(
                "❌ Chỉ chính tác giả bài viết mới có quyền xóa bài này!", ephemeral=True
            )

        await interaction.response.send_message("🗑️ Đang xóa bài viết ẩn danh...", ephemeral=True)
        try:
            if isinstance(interaction.channel, discord.Thread):
                await interaction.channel.delete()
        except discord.HTTPException as exc:
            logger.error("Không thể xóa thread confession %s: %s", thread_id, exc)
            return

        async with self._lock:
            latest_cfg = await self._load_config()
            (latest_cfg.get("posts") or {}).pop(thread_id, None)
            await self._save_config(latest_cfg)

    async def handle_delete_comment(self, interaction: discord.Interaction):
        """Cho phép tác giả bình luận (hoặc Owner ID) tự xóa bình luận ẩn danh của mình."""
        cfg = await self._load_config()
        thread_id = str(interaction.channel_id)
        post = (cfg.get("posts") or {}).get(thread_id)
        msg = interaction.message
        if not post or not msg:
            return await interaction.response.send_message("❌ Không tìm thấy dữ liệu bình luận.", ephemeral=True)

        comment = (post.get("comments") or {}).get(str(msg.id))
        if not comment:
            return await interaction.response.send_message("❌ Không tìm thấy thông tin tác giả bình luận.", ephemeral=True)

        is_author = int(comment.get("author_id", 0)) == interaction.user.id
        if not (is_author or is_confession_owner(interaction.user.id, cfg)):
            return await interaction.response.send_message(
                "❌ Chỉ chính tác giả bình luận này mới có quyền xóa!", ephemeral=True
            )

        await interaction.response.defer(ephemeral=True)
        try:
            await msg.delete()
        except discord.HTTPException as exc:
            return await interaction.edit_original_response(content=f"❌ Không thể xóa bình luận: `{exc}`")

        async with self._lock:
            latest_cfg = await self._load_config()
            latest_post = (latest_cfg.get("posts") or {}).get(thread_id)
            if latest_post and str(msg.id) in (latest_post.get("comments") or {}):
                latest_post["comments"][str(msg.id)]["deleted"] = True
                await self._save_config(latest_cfg)

        await interaction.edit_original_response(content="🗑️ Đã xóa bình luận ẩn danh của bạn.")

    # ==========================================================================
    # SLASH COMMANDS
    # ==========================================================================
    @app_commands.command(
        name="confess",
        description="Đăng bài Góp ý / Khiếu nại / Tâm sự ẩn danh lên diễn đàn (hỗ trợ đính kèm ảnh)",
    )
    @app_commands.describe(
        loai="Phân loại bài đăng",
        tieu_de="Tiêu đề ngắn gọn (tối đa 80 ký tự)",
        noi_dung="Nội dung chi tiết",
        anh="Ảnh/video đính kèm trực tiếp từ máy (tùy chọn, ẩn danh 100%)",
    )
    @app_commands.choices(
        loai=[
            app_commands.Choice(name="💬 Góp ý", value="gop_y"),
            app_commands.Choice(name="⚠️ Khiếu nại", value="khieu_nai"),
            app_commands.Choice(name="💭 Tâm sự", value="tam_su"),
        ]
    )
    async def confess_cmd(
        self,
        interaction: discord.Interaction,
        loai: app_commands.Choice[str],
        tieu_de: str,
        noi_dung: str,
        anh: Optional[discord.Attachment] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        _, msg = await self.create_confession_post(
            interaction=interaction,
            category_key=loai.value,
            title=tieu_de.strip()[:80],
            content=noi_dung.strip(),
            attachment=anh,
        )
        await interaction.edit_original_response(content=msg)

    @app_commands.command(
        name="cfs_reply",
        description="Bình luận ẩn danh trong bài Confession hiện tại (hỗ trợ đính kèm ảnh)",
    )
    @app_commands.describe(
        noi_dung="Nội dung bình luận ẩn danh",
        anh="Ảnh/meme đính kèm trực tiếp từ máy (tùy chọn)",
        tra_loi_id="ID tin nhắn bình luận muốn Reply trực tiếp (tùy chọn)",
    )
    async def cfs_reply_cmd(
        self,
        interaction: discord.Interaction,
        noi_dung: str,
        anh: Optional[discord.Attachment] = None,
        tra_loi_id: Optional[str] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        reply_msg = None
        if tra_loi_id and isinstance(interaction.channel, discord.Thread):
            cleaned_id = tra_loi_id.strip()
            if cleaned_id.isdigit():
                try:
                    reply_msg = await interaction.channel.fetch_message(int(cleaned_id))
                except discord.HTTPException:
                    return await interaction.edit_original_response(
                        content="❌ Không tìm thấy bình luận có ID đó trong bài viết này."
                    )
        _, msg = await self.create_anonymous_comment(
            interaction=interaction,
            content=noi_dung.strip(),
            reply_to_message=reply_msg,
            attachment=anh,
        )
        await interaction.edit_original_response(content=msg)

    @app_commands.command(
        name="cfs_owner",
        description="Thiết lập/cập nhật Chủ sở hữu DUY NHẤT có quyền xem danh tính Confession",
    )
    @app_commands.describe(user="Thành viên sẽ giữ quyền duy nhất xem danh tính (bỏ trống = chính bạn)")
    async def cfs_owner_cmd(
        self,
        interaction: discord.Interaction,
        user: Optional[discord.Member] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        env_owner = os.getenv("CONFESSION_OWNER_ID", "").strip()
        if env_owner.isdigit():
            return await interaction.edit_original_response(
                content="🔒 Owner ID đang được khóa cứng bởi biến môi trường `CONFESSION_OWNER_ID`."
            )

        async with self._lock:
            cfg = await self._load_config()
            current_owner = get_owner_id(cfg)
            if current_owner is not None and interaction.user.id != current_owner:
                return await interaction.edit_original_response(
                    content="🔒 Chỉ Chủ sở hữu hiện tại mới có quyền thay đổi Owner Confession!"
                )

            target = user or interaction.user
            cfg["owner_id"] = target.id
            await self._save_config(cfg)

        await interaction.edit_original_response(
            content=(
                f"🔐 Đã khóa quyền điều tra danh tính Confession cho duy nhất {target.mention} (`{target.id}`).\n"
                "Mọi Officer và GM khác đều không thể xem danh tính tác giả."
            )
        )

    @app_commands.command(
        name="cfs_check",
        description="Tra cứu danh tính tác giả & người comment ẩn danh của 1 bài Confession (Chỉ Owner)",
    )
    @app_commands.describe(ma_bai="Mã bài Confession (vd: 1 hoặc CFS-001)")
    async def cfs_check_cmd(self, interaction: discord.Interaction, ma_bai: str):
        cfg = await self._load_config()
        if not is_confession_owner(interaction.user.id, cfg):
            return await interaction.response.send_message(
                "🔒 Chỉ duy nhất Chủ sở hữu tối cao mới có quyền dùng lệnh này!", ephemeral=True
            )

        num = parse_cfs_number(ma_bai)
        if not num:
            return await interaction.response.send_message(
                "❌ Mã bài không hợp lệ. Ví dụ: `1` hoặc `CFS-001`.", ephemeral=True
            )

        posts = cfg.get("posts") or {}
        found_tid = None
        found_post = None
        for tid, p in posts.items():
            if int(p.get("cfs_number", 0)) == num:
                found_tid = tid
                found_post = p
                break

        if not found_post or not found_tid:
            return await interaction.response.send_message(
                f"❌ Không tìm thấy bài viết **#CFS-{num:03d}** trong dữ liệu.", ephemeral=True
            )

        embed = build_identity_embed(found_tid, found_post)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name="cfs_setup",
        description="Cấu hình kênh Forum Confession, bảng nút gửi bài và khóa chat thường (Officer/Owner)",
    )
    @app_commands.describe(
        forum_channel="Kênh Diễn đàn (Forum) dùng để đăng bài ẩn danh",
        panel_channel="Kênh đặt bảng nút gửi Confession (tùy chọn)",
        cooldown="Thời gian chờ giữa 2 lần gửi bài tính bằng giây (mặc định 300s, 0 = tắt)",
        khoa_chat_thuong="True = tắt quyền tạo bài & chat thường của @everyone trên Forum để tránh lộ danh tính nhầm",
        enable="Bật hoặc tắt hệ thống Confession",
    )
    @app_commands.choices(
        enable=[
            app_commands.Choice(name="Bật", value="on"),
            app_commands.Choice(name="Tắt", value="off"),
        ]
    )
    async def cfs_setup_cmd(
        self,
        interaction: discord.Interaction,
        forum_channel: Optional[discord.ForumChannel] = None,
        panel_channel: Optional[discord.TextChannel] = None,
        cooldown: Optional[app_commands.Range[int, 0, 86400]] = None,
        khoa_chat_thuong: Optional[bool] = None,
        enable: Optional[app_commands.Choice[str]] = None,
    ):
        cfg_check = await self._load_config()
        if not (is_officer(interaction.user) or is_confession_owner(interaction.user.id, cfg_check)):
            return await interaction.response.send_message("❌ Bạn không có quyền cấu hình!", ephemeral=True)

        if not any([forum_channel, panel_channel, cooldown is not None, khoa_chat_thuong is not None, enable]):
            return await interaction.response.send_message(
                "Hãy chọn ít nhất 1 tham số (`forum_channel`, `panel_channel`, `cooldown`, `khoa_chat_thuong`, `enable`).",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        changes: list[str] = []

        async with self._lock:
            cfg = await self._load_config()

            if forum_channel is not None:
                cfg["forum_channel_id"] = forum_channel.id
                changes.append(f"📌 Kênh Forum Confession: {forum_channel.mention}")

            if khoa_chat_thuong is not None:
                target_forum = forum_channel
                if target_forum is None and cfg.get("forum_channel_id") and interaction.guild:
                    ch = interaction.guild.get_channel(int(cfg["forum_channel_id"]))
                    if isinstance(ch, discord.ForumChannel):
                        target_forum = ch
                if target_forum and interaction.guild:
                    try:
                        overwrite = target_forum.overwrites_for(interaction.guild.default_role)
                        if khoa_chat_thuong:
                            overwrite.send_messages = False
                            overwrite.send_messages_in_threads = False
                            overwrite.create_public_threads = False
                            overwrite.add_reactions = True
                            changes.append(
                                f"🔒 Đã khóa tạo bài & chat thường của `@everyone` tại {target_forum.mention} "
                                "(thành viên chỉ dùng nút ẩn danh của Bot)."
                            )
                        else:
                            overwrite.send_messages_in_threads = None
                            changes.append(
                                f"🔓 Đã mở lại quyền chat thường trong Thread tại {target_forum.mention}."
                            )
                        await target_forum.set_permissions(interaction.guild.default_role, overwrite=overwrite)
                    except discord.HTTPException as exc:
                        changes.append(f"⚠️ Không thể tự đổi quyền kênh Forum (thiếu quyền Manage Channels): `{exc}`")

            if panel_channel is not None:
                try:
                    sent = await panel_channel.send(embed=build_panel_embed(), view=ConfessionPanelView(self))
                    cfg["panel_channel_id"] = panel_channel.id
                    cfg["panel_message_id"] = sent.id
                    changes.append(f"📮 Đã gửi bảng nút gửi Confession tại {panel_channel.mention}")
                except discord.HTTPException as exc:
                    changes.append(f"❌ Không thể gửi bảng nút tại {panel_channel.mention}: `{exc}`")

            if cooldown is not None:
                cfg["cooldown_seconds"] = int(cooldown)
                changes.append(f"⏱️ Cooldown gửi bài: **{cooldown} giây**")

            if enable is not None:
                cfg["enabled"] = enable.value == "on"
                state = "BẬT ✅" if cfg["enabled"] else "TẮT ❌"
                changes.append(f"⚙️ Trạng thái Confession: **{state}**")

            await self._save_config(cfg)

        if get_owner_id(cfg) is None:
            changes.append(
                "\n⚠️ **Lưu ý:** Chưa thiết lập Chủ sở hữu tra cứu danh tính — hãy gõ `/cfs_owner` để khóa quyền cho riêng bạn!"
            )

        await interaction.edit_original_response(content="\n".join(changes))


async def setup(bot: commands.Bot):
    await bot.add_cog(ConfessionCog(bot))
