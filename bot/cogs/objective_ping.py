import asyncio
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.config import STORAGE_DIR
from core.permissions import is_officer
from core.storage import load_json_async, save_json_async

logger = logging.getLogger("bot.objective_ping")

CONFIG_FILE = os.path.join(STORAGE_DIR, "tnc_objective_ping_v1.json")

# Danh sách 13 Objective BZ chia 3 hàng (5 + 5 + 3)
OBJECTIVES: dict[str, dict] = {
    # Hàng 1: Node tài nguyên
    "wood": {"label": "Wood Node", "emoji": "🪵", "row": 0, "style": discord.ButtonStyle.secondary, "color": 0x8B5A2B},
    "ore": {"label": "Ore Node", "emoji": "⛏️", "row": 0, "style": discord.ButtonStyle.secondary, "color": 0x7F8C8D},
    "fiber": {"label": "Fiber Node", "emoji": "🌿", "row": 0, "style": discord.ButtonStyle.secondary, "color": 0x27AE60},
    "hide": {"label": "Hide Node", "emoji": "🦌", "row": 0, "style": discord.ButtonStyle.secondary, "color": 0xD35400},
    "stone": {"label": "Stone Node", "emoji": "🪨", "row": 0, "style": discord.ButtonStyle.secondary, "color": 0x95A5A6},
    # Hàng 2: Core, Vortex & Chest
    "core": {"label": "Power Core", "emoji": "🟢", "row": 1, "style": discord.ButtonStyle.success, "color": 0x2ECC71},
    "vortex": {"label": "Energy Vortex", "emoji": "🟣", "row": 1, "style": discord.ButtonStyle.primary, "color": 0x9B59B6},
    "small_chest": {"label": "Small Chest", "emoji": "📦", "row": 1, "style": discord.ButtonStyle.secondary, "color": 0x3498DB},
    "medium_chest": {"label": "Medium Chest", "emoji": "🧰", "row": 1, "style": discord.ButtonStyle.primary, "color": 0x2980B9},
    "large_chest": {"label": "Large Chest", "emoji": "👑", "row": 1, "style": discord.ButtonStyle.danger, "color": 0xF1C40F},
    # Hàng 3: Crystal Spider, Outpost, Castle Outpost
    "spider": {"label": "Crystal Spider", "emoji": "🕷️", "row": 2, "style": discord.ButtonStyle.secondary, "color": 0xE74C3C},
    "outpost": {"label": "Outpost", "emoji": "🚩", "row": 2, "style": discord.ButtonStyle.danger, "color": 0xE67E22},
    "castle_outpost": {"label": "Castle Outpost", "emoji": "🏰", "row": 2, "style": discord.ButtonStyle.danger, "color": 0xC0392B},
}


def _default_config() -> dict:
    return {
        "panel_channel_id": None,
        "panel_message_id": None,
        "alert_channel_id": None,
        "ping_role_id": None,
        "active_pings": [],
    }


def parse_countdown_seconds(raw: str) -> Optional[int]:
    """Parse thời gian đếm ngược từ input người dùng sang tổng số giây.

    Hỗ trợ:
      - '15' -> 15 phút (900s)
      - '15m', '15p' -> 15 phút
      - '90s' -> 90 giây
      - '1h20', '1h20m', '1h 20p 10s' -> tổ hợp giờ/phút/giây
      - '12:30' -> 12 phút 30 giây
      - '1:10:00' -> 1 giờ 10 phút 0 giây
    """
    text = (raw or "").strip().lower()
    if not text:
        return None

    # Dạng thuần số -> phút
    if text.isdigit():
        mins = int(text)
        return mins * 60 if mins > 0 else None

    # Dạng MM:SS hoặc HH:MM:SS
    if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", text):
        parts = [int(p) for p in text.split(":")]
        if len(parts) == 2:
            total = parts[0] * 60 + parts[1]
        else:
            total = parts[0] * 3600 + parts[1] * 60 + parts[2]
        return total if total > 0 else None

    # Dạng 1h20, 1h 20m 30s, 15m, 15p, 90s
    pattern = re.fullmatch(
        r"(?:(\d+)\s*[hg](?:\s*(\d+)\s*[mp]?)?|(\d+)\s*[mp])?\s*(?:(\d+)\s*s)?",
        text,
    )
    if pattern and any(pattern.groups()):
        hours = int(pattern.group(1) or 0)
        mins = int(pattern.group(2) or pattern.group(3) or 0)
        secs = int(pattern.group(4) or 0)
        total = hours * 3600 + mins * 60 + secs
        return total if total > 0 else None

    return None


def build_panel_embed() -> discord.Embed:
    embed = discord.Embed(
        title="🎯 OBJECTIVE PING — BLACK ZONE",
        description=(
            "Bấm vào nút **loại Object** bên dưới để báo vị trí & thời gian đếm ngược cho anh em.\n"
            "• Hỗ trợ nhập thời gian: `15` (15 phút), `1h20`, `12:30`...\n"
            "• Khi hết thời gian đếm ngược, tin nhắn tự chuyển sang **🔓 Object đã mở**."
        ),
        color=0x5865F2,
    )
    embed.set_footer(text="TNC Objective Ping • Bấm nút bên dưới để tạo ping mới")
    return embed


def build_alert_embed(
    obj_key: str,
    location: str,
    expires_at: int,
    reporter_mention: str,
    tier_or_color: str = "",
    note: str = "",
    opened: bool = False,
) -> discord.Embed:
    obj = OBJECTIVES[obj_key]
    open_dt = datetime.fromtimestamp(expires_at, tz=timezone.utc)
    if opened:
        title = f"🔓 {obj['emoji']} {obj['label']} — OBJECT ĐÃ MỞ"
        countdown_text = f"**🔓 Object đã mở** (mở lúc `{open_dt:%H:%M} UTC`)"
        color = 0xE67E22
    else:
        title = f"{obj['emoji']} {obj['label']}"
        countdown_text = f"⏳ <t:{expires_at}:R> (`{open_dt:%H:%M} UTC`)"
        color = obj["color"]

    embed = discord.Embed(title=title, color=color, timestamp=datetime.now(timezone.utc))
    embed.add_field(name="📍 Map / Vị trí", value=location, inline=True)
    if tier_or_color:
        embed.add_field(name="🏷️ Tier / Màu", value=tier_or_color, inline=True)
    embed.add_field(name="⏱️ Thời gian", value=countdown_text, inline=False)
    if note:
        embed.add_field(name="📝 Ghi chú", value=note, inline=False)
    embed.add_field(name="👤 Người báo", value=reporter_mention, inline=True)
    embed.set_footer(text="Bấm nút bên dưới khi đã ăn hoặc mất Object")
    return embed


class ObjectiveModal(discord.ui.Modal):
    def __init__(self, cog: "ObjectivePingCog", obj_key: str):
        obj = OBJECTIVES[obj_key]
        super().__init__(title=f"Báo {obj['label']}")
        self.cog = cog
        self.obj_key = obj_key

        self.countdown_input = discord.ui.TextInput(
            label="Thời gian đếm ngược (CD)",
            placeholder="Ví dụ: 15 (phút), 1h20, 12:30",
            required=True,
            max_length=20,
        )
        self.location_input = discord.ui.TextInput(
            label="Map / Vị trí",
            placeholder="Ví dụ: Sunfang Ravine - góc 7h",
            required=True,
            max_length=120,
        )
        self.tier_input = discord.ui.TextInput(
            label="Tier / Màu (tùy chọn)",
            placeholder="Ví dụ: T8.4, Gold, Purple, Blue...",
            required=False,
            max_length=40,
        )
        self.note_input = discord.ui.TextInput(
            label="Ghi chú / Tình hình địch (tùy chọn)",
            placeholder="Ví dụ: Có 4 địch đang scout, cần party",
            style=discord.TextStyle.paragraph,
            required=False,
            max_length=300,
        )
        self.add_item(self.countdown_input)
        self.add_item(self.location_input)
        self.add_item(self.tier_input)
        self.add_item(self.note_input)

    async def on_submit(self, interaction: discord.Interaction):
        seconds = parse_countdown_seconds(self.countdown_input.value)
        if seconds is None or seconds > 24 * 3600:
            await interaction.response.send_message(
                "❌ Thời gian không hợp lệ. Nhập ví dụ `15` (15 phút), `1h20`, hoặc `12:30` (tối đa 24 giờ).",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        await self.cog.publish_objective(
            interaction=interaction,
            obj_key=self.obj_key,
            seconds=seconds,
            location=self.location_input.value.strip(),
            tier_or_color=self.tier_input.value.strip(),
            note=self.note_input.value.strip(),
        )


class ObjectivePanelView(discord.ui.View):
    def __init__(self, cog: "ObjectivePingCog"):
        super().__init__(timeout=None)
        self.cog = cog
        for key, info in OBJECTIVES.items():
            btn = discord.ui.Button(
                label=info["label"],
                emoji=info["emoji"],
                style=info["style"],
                row=info["row"],
                custom_id=f"objping:btn:{key}",
            )
            btn.callback = self._make_callback(key)
            self.add_item(btn)

    def _make_callback(self, obj_key: str):
        async def callback(interaction: discord.Interaction):
            await interaction.response.send_modal(ObjectiveModal(self.cog, obj_key))
        return callback


class ObjectiveAlertView(discord.ui.View):
    def __init__(self, cog: "ObjectivePingCog"):
        super().__init__(timeout=None)
        self.cog = cog

    async def _close_alert(self, interaction: discord.Interaction, status_label: str, color: int):
        await interaction.response.defer()
        msg = interaction.message
        if msg is None or not msg.embeds:
            return
        embed = msg.embeds[0].copy()
        embed.color = color
        embed.add_field(
            name="📌 Kết quả",
            value=f"{status_label} — xác nhận bởi {interaction.user.mention}",
            inline=False,
        )
        disabled_view = discord.ui.View(timeout=None)
        disabled_view.add_item(
            discord.ui.Button(label=status_label, style=discord.ButtonStyle.secondary, disabled=True)
        )
        await msg.edit(embed=embed, view=disabled_view)
        await self.cog.remove_active_ping(msg.id)

    @discord.ui.button(label="Đã ăn", emoji="✅", style=discord.ButtonStyle.success, custom_id="objping:alert:done")
    async def done_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._close_alert(interaction, "✅ Đã ăn", 0x2ECC71)

    @discord.ui.button(label="Mất / Địch ăn", emoji="❌", style=discord.ButtonStyle.secondary, custom_id="objping:alert:lost")
    async def lost_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._close_alert(interaction, "❌ Mất / Địch ăn", 0x7F8C8D)


class ObjectivePingCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._config: dict = _default_config()
        self._loaded = False
        self._sticky_lock = asyncio.Lock()
        self._expiry_task: Optional[asyncio.Task] = None
        self._wakeup = asyncio.Event()

    async def _ensure_loaded(self) -> dict:
        if not self._loaded:
            data = await load_json_async(CONFIG_FILE, _default_config)
            if isinstance(data, dict):
                merged = _default_config()
                merged.update(data)
                if not isinstance(merged.get("active_pings"), list):
                    merged["active_pings"] = []
                self._config = merged
            self._loaded = True
        return self._config

    async def _save_config(self) -> None:
        await save_json_async(self._config, CONFIG_FILE)

    async def cog_load(self) -> None:
        self.bot.add_view(ObjectivePanelView(self))
        self.bot.add_view(ObjectiveAlertView(self))
        if self._expiry_task is None or self._expiry_task.done():
            self._expiry_task = asyncio.create_task(self._expiry_loop())

    async def cog_unload(self) -> None:
        task = self._expiry_task
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._expiry_task = None

    async def remove_active_ping(self, message_id: int) -> None:
        try:
            cfg = await self._ensure_loaded()
            before = len(cfg["active_pings"])
            cfg["active_pings"] = [p for p in cfg["active_pings"] if int(p.get("message_id", 0)) != message_id]
            if len(cfg["active_pings"]) != before:
                await self._save_config()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Không xóa được active ping %s: %s", message_id, exc)

    async def _mark_ping_opened(self, ping: dict) -> None:
        channel_id = int(ping["channel_id"])
        message_id = int(ping["message_id"])
        try:
            channel = self.bot.get_channel(channel_id)
            if channel is None:
                channel = await self.bot.fetch_channel(channel_id)
            if not hasattr(channel, "fetch_message"):
                return
            msg = await channel.fetch_message(message_id)
            if not msg.embeds:
                return
            embed = build_alert_embed(
                obj_key=ping["obj_key"],
                location=ping["location"],
                expires_at=int(ping["expires_at"]),
                reporter_mention=ping["reporter_mention"],
                tier_or_color=ping.get("tier_or_color", ""),
                note=ping.get("note", ""),
                opened=True,
            )
            await msg.edit(embed=embed)
        except (discord.NotFound, discord.Forbidden):
            pass
        except Exception as exc:  # noqa: BLE001
            logger.warning("Lỗi đánh dấu Object đã mở (msg %s): %s", message_id, exc)

    async def _process_expired_once(self, now_ts: Optional[int] = None) -> Optional[float]:
        now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        cfg = await self._ensure_loaded()
        active = cfg.get("active_pings", [])
        if not active:
            return None

        due = [p for p in active if int(p.get("expires_at", 0)) <= now_ts]
        remaining = [p for p in active if int(p.get("expires_at", 0)) > now_ts]

        if due:
            for ping in due:
                await self._mark_ping_opened(ping)
            cfg["active_pings"] = remaining
            try:
                await self._save_config()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Không lưu được danh sách active_pings sau khi mở: %s", exc)

        if not remaining:
            return None
        next_exp = min(int(p["expires_at"]) for p in remaining)
        return max(1.0, float(next_exp - now_ts))

    async def _expiry_loop(self) -> None:
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                wait_sec = await self._process_expired_once()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Lỗi vòng lặp expiry Objective Ping: %s", exc)
                wait_sec = 30.0

            self._wakeup.clear()
            try:
                if wait_sec is None:
                    await self._wakeup.wait()
                else:
                    await asyncio.wait_for(self._wakeup.wait(), timeout=wait_sec)
            except asyncio.TimeoutError:
                pass

    async def publish_objective(
        self,
        interaction: discord.Interaction,
        obj_key: str,
        seconds: int,
        location: str,
        tier_or_color: str = "",
        note: str = "",
    ) -> None:
        try:
            cfg = await self._ensure_loaded()
            panel_channel_id = cfg.get("panel_channel_id") or (interaction.channel.id if interaction.channel else None)
            alert_channel_id = cfg.get("alert_channel_id") or panel_channel_id
            if not alert_channel_id:
                await interaction.edit_original_response(content="❌ Chưa xác định được kênh gửi Objective Ping.")
                return

            target = self.bot.get_channel(int(alert_channel_id))
            if target is None:
                target = await self.bot.fetch_channel(int(alert_channel_id))

            expires_at = int((datetime.now(timezone.utc) + timedelta(seconds=seconds)).timestamp())
            embed = build_alert_embed(
                obj_key=obj_key,
                location=location,
                expires_at=expires_at,
                reporter_mention=interaction.user.mention,
                tier_or_color=tier_or_color,
                note=note,
                opened=False,
            )
            ping_role_id = cfg.get("ping_role_id")
            content = f"<@&{ping_role_id}>" if ping_role_id else None

            alert_msg = await target.send(
                content=content,
                embed=embed,
                view=ObjectiveAlertView(self),
                allowed_mentions=discord.AllowedMentions(roles=True),
            )

            cfg["active_pings"].append({
                "channel_id": target.id,
                "message_id": alert_msg.id,
                "obj_key": obj_key,
                "location": location,
                "tier_or_color": tier_or_color,
                "note": note,
                "reporter_mention": interaction.user.mention,
                "expires_at": expires_at,
            })

            # Nếu chế độ 1 kênh (alert == panel) -> Sticky Panel trôi xuống đáy
            if panel_channel_id and int(alert_channel_id) == int(panel_channel_id):
                async with self._sticky_lock:
                    old_panel_id = cfg.get("panel_message_id")
                    if old_panel_id:
                        try:
                            old_msg = target.get_partial_message(int(old_panel_id))
                            await old_msg.delete()
                        except (discord.NotFound, discord.Forbidden):
                            pass
                        except Exception as exc:  # noqa: BLE001
                            logger.warning("Không xóa được bảng nút cũ: %s", exc)
                    new_panel = await target.send(embed=build_panel_embed(), view=ObjectivePanelView(self))
                    cfg["panel_message_id"] = new_panel.id

            await self._save_config()
            self._wakeup.set()
            await interaction.edit_original_response(content=f"✅ Đã ping **{OBJECTIVES[obj_key]['label']}** tại {target.mention}!")
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Không gửi được Objective Ping: `{exc}`")

    objping_group = app_commands.Group(
        name="objping",
        description="Cấu hình kênh Objective Ping Black Zone (Officer)",
    )

    @objping_group.command(name="setup", description="Đặt bảng nút Objective Ping (hỗ trợ 1 kênh Sticky hoặc tách 2 kênh)")
    @app_commands.describe(
        panel_channel="Kênh đặt bảng nút bấm (mặc định: kênh hiện tại)",
        alert_channel="Kênh nhận tin nhắn ping (bỏ trống = cùng kênh, bảng nút tự trôi xuống đáy)",
        ping_role="Role sẽ được tag mỗi khi có Objective mới (tùy chọn)",
    )
    async def setup_cmd(
        self,
        interaction: discord.Interaction,
        panel_channel: Optional[discord.TextChannel] = None,
        alert_channel: Optional[discord.TextChannel] = None,
        ping_role: Optional[discord.Role] = None,
    ):
        if not is_officer(interaction.user):
            await interaction.response.send_message("❌ Chỉ Officer trở lên mới được cấu hình Objective Ping.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        p_chan = panel_channel or interaction.channel
        if p_chan is None or not hasattr(p_chan, "send"):
            await interaction.edit_original_response(content="❌ Kênh đặt bảng nút không hợp lệ.")
            return
        a_chan = alert_channel or p_chan

        try:
            cfg = await self._ensure_loaded()
            panel_msg = await p_chan.send(embed=build_panel_embed(), view=ObjectivePanelView(self))
            cfg["panel_channel_id"] = p_chan.id
            cfg["panel_message_id"] = panel_msg.id
            cfg["alert_channel_id"] = a_chan.id
            if ping_role is not None:
                cfg["ping_role_id"] = ping_role.id
            await self._save_config()

            mode = "1 kênh (Sticky Panel tự trôi xuống đáy)" if p_chan.id == a_chan.id else f"2 kênh (Nút: {p_chan.mention} → Ping: {a_chan.mention})"
            role_text = f"<@&{cfg['ping_role_id']}>" if cfg.get("ping_role_id") else "Không tag role"
            await interaction.edit_original_response(
                content=f"✅ Đã cài đặt **Objective Ping**!\n• Chế độ: {mode}\n• Tag role: {role_text}"
            )
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Lỗi cài đặt Objective Ping: `{exc}`")

    @objping_group.command(name="config", description="Đổi kênh nhận ping hoặc role tag mà không cần tạo lại bảng nút")
    @app_commands.describe(
        alert_channel="Kênh nhận tin nhắn ping mới",
        ping_role="Role muốn tag khi có ping mới",
        clear_role="Chọn True để tắt tag role",
    )
    async def config_cmd(
        self,
        interaction: discord.Interaction,
        alert_channel: Optional[discord.TextChannel] = None,
        ping_role: Optional[discord.Role] = None,
        clear_role: Optional[bool] = False,
    ):
        if not is_officer(interaction.user):
            await interaction.response.send_message("❌ Chỉ Officer trở lên mới được cấu hình Objective Ping.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        try:
            cfg = await self._ensure_loaded()
            if alert_channel is not None:
                cfg["alert_channel_id"] = alert_channel.id
            if clear_role:
                cfg["ping_role_id"] = None
            elif ping_role is not None:
                cfg["ping_role_id"] = ping_role.id
            await self._save_config()
            await interaction.edit_original_response(content="✅ Đã cập nhật cấu hình Objective Ping.")
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Không lưu được cấu hình: `{exc}`")

    @objping_group.command(name="status", description="Xem cấu hình Objective Ping hiện tại")
    async def status_cmd(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            cfg = await self._ensure_loaded()
            p_id = cfg.get("panel_channel_id")
            a_id = cfg.get("alert_channel_id")
            r_id = cfg.get("ping_role_id")
            mode = "Chưa cài đặt (dùng `/objping setup`)"
            if p_id:
                mode = f"1 kênh Sticky (<#{p_id}>)" if a_id == p_id else f"2 kênh (Nút: <#{p_id}> → Ping: <#{a_id}>)"
            role_text = f"<@&{r_id}>" if r_id else "Không tag role"
            active_count = len(cfg.get("active_pings", []))
            await interaction.edit_original_response(
                content=(
                    f"🎯 **Objective Ping Status**\n"
                    f"• Chế độ: {mode}\n"
                    f"• Role tag: {role_text}\n"
                    f"• Objective đang đếm ngược: `{active_count}`"
                )
            )
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Không đọc được cấu hình: `{exc}`")


async def setup(bot: commands.Bot):
    await bot.add_cog(ObjectivePingCog(bot))
