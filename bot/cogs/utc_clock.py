import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.config import STORAGE_DIR
from core.permissions import is_officer
from core.storage import load_json_async, save_json_async

logger = logging.getLogger("bot.utc_clock")

CONFIG_FILE = os.path.join(STORAGE_DIR, "tnc_utc_clock_v1.json")
MAINTENANCE_HOUR_UTC = 10


def _default_config() -> dict:
    return {
        "presence_enabled": True,
        "channel_id": None,
        "message_id": None,
    }


def next_maintenance_timestamp(now: datetime) -> int:
    """Tính Unix timestamp của mốc Maintenance 10:00 UTC tiếp theo."""
    utc_now = now.astimezone(timezone.utc)
    target = utc_now.replace(hour=MAINTENANCE_HOUR_UTC, minute=0, second=0, microsecond=0)
    if utc_now >= target:
        target += timedelta(days=1)
    return int(target.timestamp())


def format_presence_text(now: datetime) -> str:
    utc_now = now.astimezone(timezone.utc)
    return f"🕒 {utc_now:%H:%M} UTC"


def build_clock_embed(now: datetime) -> discord.Embed:
    utc_now = now.astimezone(timezone.utc)
    maint_ts = next_maintenance_timestamp(utc_now)
    embed = discord.Embed(
        title="🕒 ĐỒNG HỒ ALBION (UTC)",
        color=0x3498DB,
        timestamp=utc_now,
    )
    embed.add_field(
        name="Giờ UTC hiện tại",
        value=f"**`{utc_now:%H:%M} UTC`**",
        inline=True,
    )
    embed.add_field(
        name="Ngày UTC",
        value=f"`{utc_now:%d/%m/%Y}`",
        inline=True,
    )
    embed.add_field(
        name="Maintenance (10:00 UTC)",
        value=f"<t:{maint_ts}:R>",
        inline=False,
    )
    embed.set_footer(text="Cập nhật tự động mỗi phút • 0 Audit Log")
    return embed


class UtcClockCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._config: dict = _default_config()
        self._loaded = False
        self._last_minute_key: Optional[str] = None
        self._loop_task: Optional[asyncio.Task] = None

    async def _ensure_loaded(self) -> dict:
        if not self._loaded:
            data = await load_json_async(CONFIG_FILE, _default_config)
            if isinstance(data, dict):
                merged = _default_config()
                merged.update(data)
                self._config = merged
            self._loaded = True
        return self._config

    async def _save_config(self) -> None:
        await save_json_async(self._config, CONFIG_FILE)

    async def cog_load(self) -> None:
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._clock_loop())

    async def cog_unload(self) -> None:
        task = self._loop_task
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._loop_task = None

    async def _tick_once(self, now: Optional[datetime] = None) -> None:
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        minute_key = now.strftime("%Y-%m-%d %H:%M")

        if self._config.get("presence_enabled", True) and minute_key != self._last_minute_key:
            try:
                await self.bot.change_presence(
                    activity=discord.CustomActivity(name=format_presence_text(now))
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Không cập nhật được Custom Status UTC: %s", exc)

        channel_id = self._config.get("channel_id")
        message_id = self._config.get("message_id")
        if channel_id and message_id and minute_key != self._last_minute_key:
            await self._update_panel_message(int(channel_id), int(message_id), now)

        self._last_minute_key = minute_key

    async def _update_panel_message(self, channel_id: int, message_id: int, now: datetime) -> None:
        try:
            channel = self.bot.get_channel(channel_id)
            if channel is None:
                channel = await self.bot.fetch_channel(channel_id)
            if not hasattr(channel, "get_partial_message"):
                return
            partial = channel.get_partial_message(message_id)
            await partial.edit(embed=build_clock_embed(now))
        except (discord.NotFound, discord.Forbidden) as exc:
            logger.warning("Panel đồng hồ UTC không còn truy cập được (%s) — tạm dừng cập nhật panel.", exc)
            self._config["channel_id"] = None
            self._config["message_id"] = None
            try:
                await self._save_config()
            except Exception as save_exc:  # noqa: BLE001
                logger.warning("Không lưu được trạng thái gỡ panel UTC: %s", save_exc)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Lỗi cập nhật bảng đồng hồ UTC: %s", exc)

    async def _clock_loop(self) -> None:
        await self.bot.wait_until_ready()
        try:
            await self._ensure_loaded()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Không đọc được cấu hình UTC Clock khi khởi động: %s", exc)

        while not self.bot.is_closed():
            now = datetime.now(timezone.utc)
            await self._tick_once(now)
            sleep_seconds = max(1.0, 60.0 - (now.second + now.microsecond / 1_000_000.0))
            await asyncio.sleep(sleep_seconds)

    utcclock_group = app_commands.Group(
        name="utcclock",
        description="Quản lý đồng hồ UTC thời gian thực (0 Audit Log)",
    )

    @utcclock_group.command(name="panel", description="Đặt bảng đồng hồ UTC tự cập nhật vào kênh (Officer)")
    @app_commands.describe(channel="Kênh đặt bảng đồng hồ (mặc định: kênh hiện tại)")
    async def panel_cmd(
        self,
        interaction: discord.Interaction,
        channel: Optional[discord.TextChannel] = None,
    ):
        if not is_officer(interaction.user):
            await interaction.response.send_message("❌ Chỉ Officer trở lên mới được dùng lệnh này.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        target = channel or interaction.channel
        if target is None or not hasattr(target, "send"):
            await interaction.edit_original_response(content="❌ Không xác định được kênh văn bản hợp lệ.")
            return

        try:
            await self._ensure_loaded()
            now = datetime.now(timezone.utc)
            msg = await target.send(embed=build_clock_embed(now))
            self._config["channel_id"] = target.id
            self._config["message_id"] = msg.id
            await self._save_config()
            self._last_minute_key = None
            await interaction.edit_original_response(
                content=f"✅ Đã đặt bảng đồng hồ UTC tại {target.mention} (tự cập nhật mỗi phút, 0 Audit Log)."
            )
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Không tạo được bảng đồng hồ UTC: `{exc}`")

    @utcclock_group.command(name="remove", description="Dừng cập nhật bảng đồng hồ UTC hiện tại (Officer)")
    async def remove_cmd(self, interaction: discord.Interaction):
        if not is_officer(interaction.user):
            await interaction.response.send_message("❌ Chỉ Officer trở lên mới được dùng lệnh này.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        try:
            await self._ensure_loaded()
            self._config["channel_id"] = None
            self._config["message_id"] = None
            await self._save_config()
            await interaction.edit_original_response(content="✅ Đã ngừng cập nhật bảng đồng hồ UTC.")
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Không lưu được thay đổi: `{exc}`")

    @utcclock_group.command(name="presence", description="Bật/tắt đồng hồ UTC trên dòng Trạng thái của Bot (Officer)")
    @app_commands.choices(
        state=[
            app_commands.Choice(name="Bật", value="on"),
            app_commands.Choice(name="Tắt", value="off"),
        ]
    )
    async def presence_cmd(self, interaction: discord.Interaction, state: app_commands.Choice[str]):
        if not is_officer(interaction.user):
            await interaction.response.send_message("❌ Chỉ Officer trở lên mới được dùng lệnh này.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        enabled = state.value == "on"
        try:
            await self._ensure_loaded()
            self._config["presence_enabled"] = enabled
            await self._save_config()
            self._last_minute_key = None
            if enabled:
                await self.bot.change_presence(
                    activity=discord.CustomActivity(name=format_presence_text(datetime.now(timezone.utc)))
                )
            else:
                await self.bot.change_presence(activity=None)
            status_text = "bật" if enabled else "tắt"
            await interaction.edit_original_response(content=f"✅ Đã **{status_text}** đồng hồ UTC trên Trạng thái Bot.")
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Không cập nhật được cấu hình: `{exc}`")

    @utcclock_group.command(name="status", description="Xem trạng thái đồng hồ UTC hiện tại")
    async def status_cmd(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            cfg = await self._ensure_loaded()
            presence = "✅ Đang bật" if cfg.get("presence_enabled", True) else "⛔ Đang tắt"
            ch_id = cfg.get("channel_id")
            msg_id = cfg.get("message_id")
            panel = f"<#{ch_id}> (msg `{msg_id}`)" if ch_id and msg_id else "Chưa đặt (dùng `/utcclock panel`)"
            now = datetime.now(timezone.utc)
            await interaction.edit_original_response(
                content=(
                    f"🕒 **Giờ UTC hiện tại:** `{now:%H:%M} UTC` ({now:%d/%m/%Y})\n"
                    f"• Trạng thái Bot (cột phải): {presence}\n"
                    f"• Bảng đồng hồ Embed: {panel}"
                )
            )
        except Exception as exc:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Không đọc được cấu hình UTC Clock: `{exc}`")


async def setup(bot: commands.Bot):
    await bot.add_cog(UtcClockCog(bot))
