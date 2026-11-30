import asyncio
import logging
import os
import re
import weakref
from typing import Optional

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from core.config import GEMINI_API_KEY, STORAGE_DIR
from core.permissions import is_officer
from core.storage import load_json_async, save_json_async

logger = logging.getLogger("bot.sbi_announcements")

CONFIG_FILE = os.path.join(STORAGE_DIR, "tnc_sbi_translator_v1.json")
DEFAULT_CHANNEL_IDS = [712542204002041866, 1576868493675208844]
FLAG_EMOJI = "🇻🇳"
MAX_CHUNK_LEN = 1900
MAX_THREAD_NAME_LEN = 95
MAX_TRACKED_THREADS = 500

GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-flash-latest",
]

MSG_LINK_RE = re.compile(
    r"(?:https?://(?:canary\.|ptb\.)?discord(?:app)?\.com/channels/\d+/(?P<channel_id>\d+)/(?P<message_id>\d+))"
    r"|^(?P<raw_id>\d+)$"
)


def _default_config() -> dict:
    return {
        "enabled": True,
        "channel_ids": list(DEFAULT_CHANNEL_IDS),
        "ping_role_id": None,
        "gemini_api_key": None,
        "threads": {},
    }


def mask_key(k: Optional[str]) -> str:
    """Che giấu key để hiển thị an toàn trên giao diện."""
    if not k:
        return "None"
    cleaned = str(k).strip()
    if len(cleaned) < 12:
        return "******"
    return f"`{cleaned[:7]}...{cleaned[-4:]}`"


def build_translation_prompt(source_text: str) -> str:
    """Tạo prompt Gemini dịch thông báo SBI sang tiếng Việt, giữ nguyên thuật ngữ game Albion."""
    return (
        "Bạn là biên dịch viên chuyên dịch thông báo chính thức từ Sandbox Interactive (SBI) "
        "của game Albion Online sang tiếng Việt cho cộng đồng game thủ.\n\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Dịch mượt mà, tự nhiên, đúng văn phong game thủ Việt Nam.\n"
        "2. GIỮ NGUYÊN BẰNG TIẾNG ANH toàn bộ các thuật ngữ, chế độ chơi, địa danh và tên riêng đặc thù "
        "của Albion Online — TUYỆT ĐỐI KHÔNG dịch sang tiếng Việt các từ như: "
        "Black Zone, BZ, Red Zone, Yellow Zone, Blue Zone, Mists, Avalonian Roads, Corrupted Dungeons, "
        "Hellgate, Crystal Arena, Guild Season, Outpost, Castle, Castle Outpost, Power Core, Energy Vortex, "
        "ZvZ, GvG, CTA, Fame, Silver, Gold, Premium, Patch Notes, Hotfix, Dev Talk, Maintenance, Tier, "
        "IP, Item Power, Hideout, Territory, Siphoned Energy, tên vũ khí/giáp/kỹ năng/map/boss.\n"
        "3. Giữ nguyên định dạng Markdown (heading, in đậm, danh sách gạch đầu dòng, link URL).\n"
        "4. KHÔNG thêm lời chào, giải thích thừa hay bình luận ngoài nội dung thông báo.\n"
        "5. Trả lời đúng định dạng 2 phần:\n"
        "   - Dòng đầu tiên: TIÊU ĐỀ: 🇻🇳 [Loại tin] Tóm tắt ngắn gọn dưới 75 ký tự "
        "(giữ nguyên thuật ngữ game tiếng Anh).\n"
        "   - Từ dòng thứ 2 trở đi: Toàn bộ nội dung bản dịch tiếng Việt.\n\n"
        "NỘI DUNG GỐC CẦN DỊCH:\n"
        f"{source_text}"
    )


def extract_message_text(message: discord.Message) -> str:
    """Trích xuất toàn bộ nội dung văn bản từ content và embeds của tin nhắn (giữ Markdown)."""
    parts: list[str] = []

    content = (getattr(message, "content", None) or "").strip()
    if content:
        parts.append(content)

    for embed in getattr(message, "embeds", None) or []:
        embed_lines: list[str] = []
        title = (getattr(embed, "title", None) or "").strip()
        if title:
            embed_lines.append(f"**{title}**")
        description = (getattr(embed, "description", None) or "").strip()
        if description:
            embed_lines.append(description)
        for field in getattr(embed, "fields", None) or []:
            f_name = (getattr(field, "name", None) or "").strip()
            f_val = (getattr(field, "value", None) or "").strip()
            if f_name and f_val:
                embed_lines.append(f"**{f_name}**\n{f_val}")
            elif f_val:
                embed_lines.append(f_val)
        url = (getattr(embed, "url", None) or "").strip()
        if url and url not in content and all(url not in line for line in embed_lines):
            embed_lines.append(url)
        if embed_lines:
            parts.append("\n".join(embed_lines))

    return "\n\n".join(parts).strip()


def parse_gemini_translation(raw: str, fallback_title: str = "🇻🇳 Bản dịch thông báo SBI") -> tuple[str, str]:
    """Tách dòng 'TIÊU ĐỀ:' và phần thân bản dịch từ output Gemini."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return fallback_title, ""

    lines = cleaned.splitlines()
    first_idx = None
    for idx, line in enumerate(lines):
        if line.strip():
            first_idx = idx
            break

    if first_idx is None:
        return fallback_title, ""

    first_line = lines[first_idx].strip()
    # Cho phép 'TIÊU ĐỀ:' hoặc '**TIÊU ĐỀ:**'
    match = re.match(r"^(?:\*{1,2})?tiêu\s*đề\s*:(?:\*{1,2})?\s*(.+)$", first_line, flags=re.IGNORECASE)
    if match:
        title = match.group(1).strip().strip("*").strip()
        body = "\n".join(lines[first_idx + 1 :]).strip()
    else:
        title = fallback_title
        body = cleaned

    if not title:
        title = fallback_title
    if not title.startswith(FLAG_EMOJI):
        title = f"{FLAG_EMOJI} {title}"
    if len(title) > MAX_THREAD_NAME_LEN:
        title = title[: MAX_THREAD_NAME_LEN - 1].rstrip() + "…"

    return title, body or cleaned


def split_message(text: str, limit: int = MAX_CHUNK_LEN) -> list[str]:
    """Chia văn bản dài thành các đoạn <= limit ký tự, ưu tiên cắt theo đoạn văn / dòng."""
    remaining = (text or "").strip()
    if not remaining:
        return []
    if len(remaining) <= limit:
        return [remaining]

    chunks: list[str] = []
    while len(remaining) > limit:
        cut = remaining.rfind("\n\n", 0, limit)
        if cut < limit // 3:
            cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 3:
            cut = remaining.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit

        chunk = remaining[:cut].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[cut:].strip()

    if remaining:
        chunks.append(remaining)
    return chunks


def parse_message_reference(raw: str) -> tuple[Optional[int], Optional[int]]:
    """Parse message ID hoặc Discord message link -> (channel_id | None, message_id | None)."""
    text = (raw or "").strip()
    m = MSG_LINK_RE.search(text)
    if not m:
        return None, None
    if m.group("raw_id"):
        return None, int(m.group("raw_id"))
    return int(m.group("channel_id")), int(m.group("message_id"))


async def call_gemini_translate(source_text: str, cfg: Optional[dict] = None) -> Optional[str]:
    """Gọi Gemini REST API để dịch thông báo (hỗ trợ fallback model và fallback key từ Supabase)."""
    api_key = (
        os.getenv("GEMINI_API_KEY", "")
        or (cfg.get("gemini_api_key") if isinstance(cfg, dict) else "")
        or GEMINI_API_KEY
    )
    if not api_key:
        logger.warning("Thiếu GEMINI_API_KEY — bỏ qua dịch thông báo SBI.")
        return None

    payload = {
        "contents": [{"parts": [{"text": build_translation_prompt(source_text)}]}],
        "generationConfig": {"temperature": 0.25, "maxOutputTokens": 4096},
    }

    try:
        async with aiohttp.ClientSession() as session:
            for model in GEMINI_MODELS:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                try:
                    async with session.post(
                        url,
                        json=payload,
                        headers={"Content-Type": "application/json"},
                        timeout=aiohttp.ClientTimeout(total=45),
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            candidates = data.get("candidates") or []
                            if candidates:
                                parts = candidates[0].get("content", {}).get("parts") or []
                                text = "".join(p.get("text", "") for p in parts).strip()
                                if text:
                                    return text
                        else:
                            err_body = await resp.text()
                            logger.warning(
                                "Gemini model %s HTTP %s: %s — thử model tiếp theo...",
                                model,
                                resp.status,
                                err_body[:150],
                            )
                except (asyncio.TimeoutError, aiohttp.ClientError) as sub_err:
                    logger.warning("Gemini model %s lỗi: %s — thử model tiếp theo...", model, sub_err)
    except Exception as exc:  # noqa: BLE001 — CI-safe, không crash bot
        logger.error("Lỗi gọi Gemini API: %s", exc)
        return None

    return None


class SBIAnnouncementsCog(commands.Cog):
    """Tự động dịch thông báo từ kênh Announcement SBI Albion Online sang tiếng Việt vào Thread."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._config_lock = asyncio.Lock()
        self._msg_locks: weakref.WeakValueDictionary[int, asyncio.Lock] = weakref.WeakValueDictionary()
        self._ctx_menu = app_commands.ContextMenu(
            name="Dịch sang tiếng Việt",
            callback=self._context_translate_callback,
        )

    async def cog_load(self):
        self.bot.tree.add_command(self._ctx_menu)

    async def cog_unload(self):
        self.bot.tree.remove_command(self._ctx_menu.name, type=self._ctx_menu.type)

    def _get_msg_lock(self, message_id: int) -> asyncio.Lock:
        lock = self._msg_locks.get(message_id)
        if lock is None:
            lock = asyncio.Lock()
            self._msg_locks[message_id] = lock
        return lock

    async def _load_config(self) -> dict:
        try:
            cfg = await load_json_async(CONFIG_FILE, _default_config)
        except Exception as exc:  # noqa: BLE001 — CI-safe fallback
            logger.error("Không thể tải cấu hình SBI Translator: %s", exc)
            return _default_config()
        if not isinstance(cfg, dict):
            return _default_config()
        defaults = _default_config()
        for k, v in defaults.items():
            cfg.setdefault(k, v)
        return cfg

    async def _save_config(self, cfg: dict):
        # Giới hạn số bản ghi threads để tránh phình JSON trên Supabase
        threads = cfg.get("threads") or {}
        if len(threads) > MAX_TRACKED_THREADS:
            keys_to_keep = list(threads.keys())[-MAX_TRACKED_THREADS:]
            cfg["threads"] = {k: threads[k] for k in keys_to_keep}
        await save_json_async(cfg, CONFIG_FILE)

    async def _resolve_existing_thread(
        self, message: discord.Message, cfg: dict
    ) -> Optional[discord.Thread]:
        existing = getattr(message, "thread", None)
        if existing is not None:
            return existing
        thread_id_raw = (cfg.get("threads") or {}).get(str(message.id))
        if not thread_id_raw:
            return None
        try:
            thread_id = int(thread_id_raw)
        except (TypeError, ValueError):
            return None
        guild = getattr(message, "guild", None)
        thread = guild.get_thread(thread_id) if guild else None
        if thread is not None:
            return thread
        try:
            fetched = await self.bot.fetch_channel(thread_id)
            if isinstance(fetched, discord.Thread):
                return fetched
        except Exception:
            return None
        return None

    async def _translate_and_post(
        self,
        message: discord.Message,
        *,
        force: bool = False,
        cfg: Optional[dict] = None,
    ) -> tuple[bool, str, Optional[discord.Thread]]:
        """Dịch tin nhắn và đăng vào Thread. Trả về (ok, thông_báo, thread)."""
        lock = self._get_msg_lock(message.id)
        async with lock:
            if cfg is None:
                cfg = await self._load_config()

            existing_thread = await self._resolve_existing_thread(message, cfg)
            if existing_thread is not None and not force:
                return False, "Tin nhắn này đã được dịch trước đó.", existing_thread

            source_text = extract_message_text(message)
            if not source_text:
                return False, "❌ Tin nhắn không có nội dung văn bản hoặc Embed để dịch.", None

            raw_result = await call_gemini_translate(source_text, cfg=cfg)
            if not raw_result:
                return False, "⚠️ Không thể dịch (thiếu `GEMINI_API_KEY` hoặc lỗi kết nối Gemini).", None

            title, translated_body = parse_gemini_translation(raw_result)
            if not translated_body:
                return False, "⚠️ Gemini trả về nội dung rỗng.", None

            thread = existing_thread
            is_retranslate = thread is not None
            if thread is None:
                try:
                    thread = await message.create_thread(
                        name=title,
                        auto_archive_duration=1440,
                    )
                except discord.HTTPException as exc:
                    logger.error("Không tạo được Thread cho message %s: %s", message.id, exc)
                    return False, f"❌ Không thể tạo Thread (kiểm tra quyền Create Public Threads): `{exc}`", None

            header_prefix = ""
            ping_role_id = cfg.get("ping_role_id")
            if ping_role_id and not is_retranslate:
                header_prefix += f"<@&{ping_role_id}>\n"
            if is_retranslate:
                header_prefix += "🔄 **Bản dịch mới (đã dịch lại):**\n\n"

            first_limit = max(200, MAX_CHUNK_LEN - len(header_prefix))
            chunks = split_message(translated_body, limit=MAX_CHUNK_LEN)
            if header_prefix and chunks:
                if len(header_prefix) + len(chunks[0]) <= 2000:
                    chunks[0] = header_prefix + chunks[0]
                else:
                    # Cắt lại chunk đầu nếu ghép prefix vượt 2000 ký tự
                    head_chunks = split_message(chunks[0], limit=first_limit)
                    head_chunks[0] = header_prefix + head_chunks[0]
                    chunks = head_chunks + chunks[1:]

            try:
                for chunk in chunks:
                    await thread.send(chunk)
            except discord.HTTPException as exc:
                logger.error("Lỗi gửi bản dịch vào Thread %s: %s", thread.id, exc)
                return False, f"❌ Lỗi gửi tin nhắn vào Thread: `{exc}`", thread

            try:
                await message.add_reaction(FLAG_EMOJI)
            except Exception:
                pass

            try:
                async with self._config_lock:
                    latest_cfg = await self._load_config()
                    latest_cfg.setdefault("threads", {})[str(message.id)] = str(thread.id)
                    await self._save_config(latest_cfg)
            except Exception as exc:
                logger.error("Không lưu được mapping thread vào Storage: %s", exc)

            return True, f"✅ Đã dịch xong tại Thread {thread.mention} {FLAG_EMOJI}", thread

    # ==========================================================================
    # EVENT LISTENER — TỰ ĐỘNG DỊCH TIN MỚI TỪ KÊNH SBI
    # ==========================================================================
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # Bỏ qua tin của chính bot, nhưng KHÔNG bỏ qua webhook/crosspost từ server SBI
        if self.bot.user and message.author.id == self.bot.user.id:
            return
        if isinstance(message.channel, discord.Thread):
            return

        cfg = await self._load_config()
        if not cfg.get("enabled", True):
            return

        monitored = {int(cid) for cid in (cfg.get("channel_ids") or [])}
        if message.channel.id not in monitored:
            return

        if str(message.id) in (cfg.get("threads") or {}):
            return
        if getattr(message, "thread", None) is not None:
            return

        await self._translate_and_post(message, force=False, cfg=cfg)

    # ==========================================================================
    # CONTEXT MENU (CHUỘT PHẢI -> APPS -> DỊCH SANG TIẾNG VIỆT)
    # ==========================================================================
    async def _context_translate_callback(
        self, interaction: discord.Interaction, message: discord.Message
    ):
        if not is_officer(interaction.user):
            return await interaction.response.send_message(
                "❌ Chỉ Officer mới có quyền dùng chức năng dịch thủ công!", ephemeral=True
            )
        if isinstance(message.channel, discord.Thread):
            return await interaction.response.send_message(
                "❌ Không thể tạo Thread bên trong một Thread khác. Hãy chọn tin nhắn ở kênh chính.",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        ok, status_msg, _ = await self._translate_and_post(message, force=True)
        await interaction.edit_original_response(content=status_msg)

    # ==========================================================================
    # SLASH COMMANDS (PHƯƠNG ÁN 3)
    # ==========================================================================
    @app_commands.command(
        name="sbi_dich_lai",
        description="Dịch hoặc dịch lại 1 tin nhắn thông báo SBI sang tiếng Việt (Officer)",
    )
    @app_commands.describe(tin_nhan="ID tin nhắn hoặc Link tin nhắn Discord cần dịch lại")
    async def sbi_retranslate_cmd(self, interaction: discord.Interaction, tin_nhan: str):
        if not is_officer(interaction.user):
            return await interaction.response.send_message("❌ Chỉ Officer mới có quyền dùng lệnh này!", ephemeral=True)

        channel_id, message_id = parse_message_reference(tin_nhan)
        if not message_id:
            return await interaction.response.send_message(
                "❌ ID hoặc Link tin nhắn không hợp lệ. Hãy copy Link tin nhắn hoặc Message ID.",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)

        target_channel = interaction.channel
        if channel_id and interaction.guild:
            found = interaction.guild.get_channel(channel_id)
            if found is not None:
                target_channel = found

        if not isinstance(target_channel, discord.TextChannel):
            return await interaction.edit_original_response(
                content="❌ Kênh chứa tin nhắn không phải kênh văn bản hợp lệ."
            )

        try:
            target_message = await target_channel.fetch_message(message_id)
        except discord.NotFound:
            return await interaction.edit_original_response(
                content="❌ Không tìm thấy tin nhắn. Nếu dùng Message ID, hãy chạy lệnh ngay tại kênh chứa tin nhắn đó."
            )
        except discord.HTTPException as exc:
            return await interaction.edit_original_response(content=f"❌ Lỗi tải tin nhắn: `{exc}`")

        _, status_msg, _ = await self._translate_and_post(target_message, force=True)
        await interaction.edit_original_response(content=status_msg)

    @app_commands.command(
        name="sbi_config",
        description="Cấu hình kênh theo dõi thông báo SBI, role ping, Gemini API Key và bật/tắt (Officer)",
    )
    @app_commands.describe(
        action="Thêm hoặc xóa kênh khỏi danh sách tự động dịch",
        channel="Kênh văn bản / Announcement cần thêm hoặc xóa",
        ping_role="Role sẽ được tag trong Thread bản dịch mới",
        clear_ping_role="Chọn True để tắt tag role",
        gemini_key="Nhập Gemini API Key mới để lưu vào Database (không cần Render)",
        clear_gemini_key="Chọn True để xóa Gemini API Key đã lưu trong Database",
        enable="Bật hoặc tắt tính năng tự động dịch",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="Thêm kênh", value="add"),
            app_commands.Choice(name="Xóa kênh", value="remove"),
        ],
        enable=[
            app_commands.Choice(name="Bật", value="on"),
            app_commands.Choice(name="Tắt", value="off"),
        ],
    )
    async def sbi_config_cmd(
        self,
        interaction: discord.Interaction,
        action: Optional[app_commands.Choice[str]] = None,
        channel: Optional[discord.TextChannel] = None,
        ping_role: Optional[discord.Role] = None,
        clear_ping_role: Optional[bool] = None,
        gemini_key: Optional[str] = None,
        clear_gemini_key: Optional[bool] = None,
        enable: Optional[app_commands.Choice[str]] = None,
    ):
        if not is_officer(interaction.user):
            return await interaction.response.send_message("❌ Chỉ Officer mới có quyền cấu hình!", ephemeral=True)

        if not any([action, channel, ping_role, clear_ping_role, gemini_key, clear_gemini_key, enable]):
            return await interaction.response.send_message(
                "Hãy chọn ít nhất 1 tùy chọn (`action` + `channel`, `ping_role`, `clear_ping_role`, `gemini_key`, `clear_gemini_key` hoặc `enable`).",
                ephemeral=True,
            )

        if action and not channel:
            return await interaction.response.send_message(
                "❌ Vui lòng chọn thêm tham số `channel` khi dùng `action`.", ephemeral=True
            )

        await interaction.response.defer(ephemeral=True)
        changes: list[str] = []

        try:
            async with self._config_lock:
                cfg = await self._load_config()
                channel_ids = [int(c) for c in (cfg.get("channel_ids") or [])]

                if channel is not None:
                    act = action.value if action else "add"
                    if act == "add":
                        if channel.id not in channel_ids:
                            channel_ids.append(channel.id)
                            changes.append(f"➕ Đã thêm kênh {channel.mention} vào danh sách theo dõi.")
                        else:
                            changes.append(f"ℹ️ Kênh {channel.mention} đã có trong danh sách.")
                    elif act == "remove":
                        if channel.id in channel_ids:
                            channel_ids.remove(channel.id)
                            changes.append(f"➖ Đã xóa kênh {channel.mention} khỏi danh sách theo dõi.")
                        else:
                            changes.append(f"ℹ️ Kênh {channel.mention} không có trong danh sách.")
                    cfg["channel_ids"] = channel_ids

                if clear_ping_role:
                    cfg["ping_role_id"] = None
                    changes.append("🔕 Đã tắt ping role trong Thread.")
                elif ping_role is not None:
                    cfg["ping_role_id"] = ping_role.id
                    changes.append(f"🔔 Đã cài ping role: {ping_role.mention}.")

                if clear_gemini_key:
                    cfg["gemini_api_key"] = None
                    changes.append("🗑️ Đã xóa Gemini API Key lưu trong Database.")
                elif gemini_key:
                    cleaned_key = gemini_key.strip()
                    cfg["gemini_api_key"] = cleaned_key
                    changes.append(f"🔑 Đã lưu Gemini API Key mới ({mask_key(cleaned_key)}) vào Database.")

                if enable is not None:
                    cfg["enabled"] = enable.value == "on"
                    state = "BẬT ✅" if cfg["enabled"] else "TẮT ❌"
                    changes.append(f"⚙️ Trạng thái tự động dịch SBI: **{state}**.")

                await self._save_config(cfg)
        except Exception as exc:
            return await interaction.edit_original_response(content=f"❌ Không thể lưu cấu hình: `{exc}`")

        await interaction.edit_original_response(content="\n".join(changes))

    @app_commands.command(
        name="sbi_status",
        description="Xem trạng thái và danh sách kênh tự động dịch thông báo SBI",
    )
    async def sbi_status_cmd(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        cfg = await self._load_config()
        guild = interaction.guild

        channel_mentions = []
        for cid in cfg.get("channel_ids") or []:
            ch = guild.get_channel(int(cid)) if guild else None
            channel_mentions.append(ch.mention if ch else f"<#{cid}> (`{cid}`)")

        ping_role_id = cfg.get("ping_role_id")
        role_text = f"<@&{ping_role_id}>" if ping_role_id else "Không ping"

        db_key = cfg.get("gemini_api_key")
        env_key = os.getenv("GEMINI_API_KEY", "") or GEMINI_API_KEY
        if env_key:
            key_status = f"✅ Sẵn sàng (từ Render: {mask_key(env_key)})"
        elif db_key:
            key_status = f"✅ Sẵn sàng (từ Database: {mask_key(db_key)})"
        else:
            key_status = "❌ Thiếu key (dùng `/sbi_config gemini_key:...`)"

        embed = discord.Embed(
            title="📰 SBI Announcement Translator — Trạng thái",
            color=0x2ECC71 if cfg.get("enabled", True) else 0x95A5A6,
        )
        embed.add_field(
            name="Trạng thái",
            value="✅ Đang BẬT" if cfg.get("enabled", True) else "❌ Đang TẮT",
            inline=True,
        )
        embed.add_field(
            name="Role Ping",
            value=role_text,
            inline=True,
        )
        embed.add_field(
            name="Gemini API Key",
            value=key_status,
            inline=False,
        )
        embed.add_field(
            name="Kênh đang theo dõi",
            value="\n".join(f"• {c}" for c in channel_mentions) if channel_mentions else "Chưa có kênh nào",
            inline=False,
        )
        embed.add_field(
            name="Số bài đã dịch",
            value=f"`{len(cfg.get('threads') or {})}` Thread",
            inline=True,
        )
        await interaction.edit_original_response(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(SBIAnnouncementsCog(bot))
