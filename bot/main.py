import asyncio
import math
import os
import shutil
import signal
import threading
import time
import traceback

import discord
from discord import app_commands
from discord.ext import commands

from core.config import BOT_SESSION_ID, GUILD_ID, TOKEN
from core.webserver import keep_alive
from core.system_logger import SystemLogger
from core.heartbeat import start as start_heartbeat

# ==============================================================================
# KHỞI TẠO BOT CORE
# ==============================================================================
EXTENSIONS = [
    "cogs.about",
    "cogs.siphoned",
    "cogs.massing",
    "cogs.lastseen",
    "cogs.guildcheck",
    "cogs.alo_tts",
    "cogs.corebank",
    "cogs.onboarding",
    "cogs.sync",
    "cogs.utc_clock",
    "cogs.objective_ping",
    "cogs.sbi_announcements",
    "cogs.confession",
]


class TNCBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(command_prefix=["!", "."], intents=intents, help_command=None)
        self._watchdog_thread: threading.Thread | None = None
        self._watchdog_stop = threading.Event()
        self._gateway_disconnected_since: float | None = None

    async def setup_hook(self):
        # Bật ghi log hệ thống trước khi load cogs để bắt được lỗi nếu có
        SystemLogger.start(self)

        for extension in EXTENSIONS:
            await self.load_extension(extension)

        guild = discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        try:
            synced = await self.tree.sync(guild=guild)
            print(f"✅ Đã sync {len(synced)} slash commands vào guild!")
        except Exception as exc:
            # Không để rate-limit 429 khi restart nhanh làm sập bot
            print(f"⚠️ Sync slash commands thất bại (bot vẫn chạy): {exc}")

        # Bật heartbeat đập tim lên Supabase (dashboard đọc trạng thái online)
        start_heartbeat(self)

    async def close(self):
        self._watchdog_stop.set()
        await super().close()


bot = TNCBot()


# ==============================================================================
# GLOBAL SLASH COMMAND ERROR HANDLER — TRÁNH "ỨNG DỤNG KHÔNG PHẢN HỒI"
# ==============================================================================
@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CommandOnCooldown):
        msg = f"⏳ Lệnh đang hồi chiêu, vui lòng thử lại sau `{error.retry_after:.1f}s`."
    elif isinstance(error, app_commands.MissingPermissions):
        msg = "❌ Bạn không có đủ quyền để dùng lệnh này."
    elif isinstance(error, app_commands.CheckFailure):
        msg = "❌ Bạn không đáp ứng điều kiện sử dụng lệnh này."
    else:
        original = getattr(error, "original", error)
        cmd_name = getattr(getattr(interaction, "command", None), "qualified_name", "unknown")
        print(f"❌ [AppCommandError] /{cmd_name}: {type(original).__name__}: {original}")
        traceback.print_exception(type(original), original, original.__traceback__)
        msg = "⚠️ Đã xảy ra lỗi khi xử lý lệnh. Vui lòng thử lại sau giây lát."

    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except Exception:
        pass


# ==============================================================================
# WATCHDOG CHẠY Ở OS THREAD RIÊNG — CHỐNG BOT CÂM / TREO EVENT LOOP / ĐỨT GATEWAY
# ==============================================================================
GATEWAY_DEAD_THRESHOLD = 180  # giây — mất kết nối hoặc treo event loop quá 3 phút thì tự restart
WATCHDOG_CHECK_INTERVAL = 15  # giây


def _trigger_restart(reason: str) -> None:
    """Dừng process để Render tự động khởi động lại sạch sẽ."""
    print(f"🔥 [Watchdog] {reason} — TỰ ĐỘNG RESTART!", flush=True)
    # Fallback cưỡng bức sau 10s nếu SIGTERM bị kẹt do thread/socket treo
    def _force_exit():
        time.sleep(10)
        os._exit(1)

    threading.Thread(target=_force_exit, name="watchdog-force-exit", daemon=True).start()
    os.kill(os.getpid(), signal.SIGTERM)


def _is_gateway_unhealthy(target_bot) -> bool:
    """Kiểm tra Discord Gateway có đang đứt/kẹt không (bắt đúng cả NaN lẫn inf)."""
    if getattr(target_bot, "_gateway_disconnected_since", None) is not None:
        return True
    try:
        if not target_bot.is_ready():
            return True
    except Exception:
        return True
    try:
        latency = target_bot.latency
        if not isinstance(latency, (int, float)) or not math.isfinite(latency):
            return True
    except Exception:
        return True
    return False


def _gateway_watchdog_loop(
    target_bot,
    stop_event: threading.Event,
    *,
    check_interval: float = WATCHDOG_CHECK_INTERVAL,
    dead_threshold: float = GATEWAY_DEAD_THRESHOLD,
) -> None:
    """Giám sát đồng thời nhịp Event Loop và kết nối Discord Gateway từ OS thread riêng."""
    loop_tick = {"t": time.monotonic()}
    gw_dead_since: float | None = None

    def _tick():
        loop_tick["t"] = time.monotonic()

    while not stop_event.is_set():
        try:
            if target_bot.is_closed():
                break
        except Exception:
            break

        try:
            target_bot.loop.call_soon_threadsafe(_tick)
        except RuntimeError:
            break  # event loop đã đóng

        if stop_event.wait(check_interval):
            break

        try:
            if target_bot.is_closed():
                break
        except Exception:
            break

        now = time.monotonic()

        # 1. Kiểm tra Event Loop bị treo/block (ví dụ call đồng bộ kẹt lâu)
        loop_lag = now - loop_tick["t"]
        if loop_lag >= dead_threshold:
            _trigger_restart(f"Event loop treo {loop_lag:.0f}s")
            return

        # 2. Kiểm tra Discord Gateway mất kết nối / latency NaN hoặc inf kéo dài
        if _is_gateway_unhealthy(target_bot):
            if gw_dead_since is None:
                gw_dead_since = getattr(target_bot, "_gateway_disconnected_since", None) or now
            dead_for = now - gw_dead_since
            if dead_for >= dead_threshold:
                _trigger_restart(f"Gateway Discord mất kết nối {dead_for:.0f}s")
                return
        else:
            gw_dead_since = None


@bot.event
async def on_disconnect():
    if bot._gateway_disconnected_since is None:
        bot._gateway_disconnected_since = time.monotonic()
        print("⚠️ [Watchdog] Mất kết nối gateway Discord. Bắt đầu đếm ngược tự restart...")


@bot.event
async def on_connect():
    if bot._gateway_disconnected_since is not None:
        bot._gateway_disconnected_since = None
        print("✅ [Watchdog] Đã kết nối lại gateway (connect). Hủy đếm ngược.")


@bot.event
async def on_resumed():
    bot._gateway_disconnected_since = None
    print("✅ [Watchdog] Đã khôi phục phiên gateway (resumed). Hủy đếm ngược.")


@bot.event
async def on_ready():
    bot._gateway_disconnected_since = None
    print(f"✅ Bot đã hoạt động: {bot.user} | ID: {bot.user.id}")
    print(f"🔍 [Check] ffmpeg path: {shutil.which('ffmpeg')}")
    bot_name = os.getenv("BOT_NAME", "TNT")
    print(f"✅ {bot_name} v40 [Siphoned + Massing + GuildCheck + ALO-TTS + CoreBank] Online! Session: {BOT_SESSION_ID}")
    if bot._watchdog_thread is None or not bot._watchdog_thread.is_alive():
        bot._watchdog_stop.clear()
        bot._watchdog_thread = threading.Thread(
            target=_gateway_watchdog_loop,
            args=(bot, bot._watchdog_stop),
            name="gateway-watchdog",
            daemon=True,
        )
        bot._watchdog_thread.start()


if __name__ == "__main__":
    keep_alive(bot)
    try:
        bot.run(TOKEN)
    except BaseException as exc:
        print(f"❌ [FATAL] bot.run() thất bại: {exc!r}", flush=True)
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
