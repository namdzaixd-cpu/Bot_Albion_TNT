import asyncio
from datetime import datetime, timezone
import hashlib
import json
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

from core.config import BOT_SESSION_ID, GUILD_ID, STORAGE_DIR, TOKEN
from core.webserver import keep_alive
from core.system_logger import SystemLogger
from core.heartbeat import start as start_heartbeat
from core.storage import load_json_async, save_json_async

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

COMMAND_SYNC_FILE = os.path.join(STORAGE_DIR, "tnc_command_sync_v1.json")
STALE_COMPONENT_GRACE_SECONDS = 1.8


def _compute_command_signature(tree: app_commands.CommandTree, guild: discord.Object) -> tuple[str, int]:
    """Tạo chữ ký SHA-256 ổn định cho toàn bộ slash/context commands trong guild."""
    commands_list = tree.get_commands(guild=guild)
    serialized = []
    for cmd in commands_list:
        try:
            serialized.append(cmd.to_dict(tree))
        except TypeError:
            serialized.append(cmd.to_dict())
    serialized.sort(key=lambda item: (str(item.get("type", "")), str(item.get("name", ""))))
    raw = json.dumps(serialized, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest(), len(commands_list)


async def _sync_commands_if_needed(target_bot: commands.Bot, guild: discord.Object) -> bool:
    """Chỉ gọi tree.sync khi chữ ký lệnh thay đổi (hoặc bật FORCE_COMMAND_SYNC=1).

    Giúp bot restart xong phản hồi ngay trong vài giây và tránh bị Discord
    rate-limit 429 khi container khởi động lại nhiều lần.
    """
    force_sync = os.getenv("FORCE_COMMAND_SYNC", "").strip().lower() in ("1", "true", "yes")
    signature, cmd_count = _compute_command_signature(target_bot.tree, guild)

    if not force_sync:
        try:
            cached = await load_json_async(COMMAND_SYNC_FILE, dict)
            if (
                isinstance(cached, dict)
                and str(cached.get("guild_id")) == str(guild.id)
                and cached.get("signature") == signature
            ):
                print(f"⚡ Slash commands không đổi ({cmd_count} lệnh) — bỏ qua tree.sync.")
                return False
        except Exception as exc:
            print(f"⚠️ Không đọc được cache chữ ký slash commands ({exc}) — sẽ sync bình thường.")

    synced = await target_bot.tree.sync(guild=guild)
    print(f"✅ Đã sync {len(synced)} slash commands vào guild!")
    try:
        await save_json_async(
            {
                "guild_id": str(guild.id),
                "signature": signature,
                "count": len(synced),
                "synced_at": datetime.now(timezone.utc).isoformat(),
            },
            COMMAND_SYNC_FILE,
        )
    except Exception as exc:
        print(f"⚠️ Không lưu được cache chữ ký slash commands: {exc}")
    return True


class TNCBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(command_prefix=["!", "."], intents=intents, help_command=None)
        self._watchdog_thread: threading.Thread | None = None
        self._watchdog_stop = threading.Event()
        self._gateway_disconnected_since: float | None = None
        self._health_metrics: dict = {
            "loop_lag_s": 0.0,
            "rx_age_s": None,
            "healthy": False,
            "soft_heals": 0,
        }

    async def setup_hook(self):
        # Bật ghi log hệ thống trước khi load cogs để bắt được lỗi nếu có
        SystemLogger.start(self)

        for extension in EXTENSIONS:
            await self.load_extension(extension)

        guild = discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        try:
            await _sync_commands_if_needed(self, guild)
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
# GLOBAL SLASH COMMAND ERROR HANDLER & STALE COMPONENT AUTO-RECOVERY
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


async def _handle_stale_component(
    interaction: discord.Interaction,
    grace_seconds: float = STALE_COMPONENT_GRACE_SECONDS,
) -> bool:
    """Nếu nút/menu cũ không còn View nào nhận sau grace_seconds, tự trả lời thay vì treo 3s."""
    await asyncio.sleep(grace_seconds)
    try:
        if interaction.response.is_done():
            return False
        await interaction.response.send_message(
            "⏳ Nút hoặc bảng tương tác này đã cũ/hết hạn sau lần cập nhật bot. "
            "Vui lòng dùng bảng mới nhất hoặc gọi lại lệnh tương ứng.",
            ephemeral=True,
        )
        return True
    except Exception:
        return False


@bot.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type == discord.InteractionType.component:
        asyncio.create_task(_handle_stale_component(interaction))


# ==============================================================================
# WATCHDOG 3 TẦNG + PHỤC HỒI 2 NẤC (OS THREAD RIÊNG)
# ==============================================================================
GATEWAY_DEAD_THRESHOLD = 180          # giây — Nấc 1: Soft Heal (hoặc restart nếu treo Event Loop)
GATEWAY_HARD_RESTART_THRESHOLD = 300  # giây — Nấc 2: Hard Restart nếu Soft Heal không cứu được
WATCHDOG_CHECK_INTERVAL = 15          # giây


def _trigger_restart(reason: str) -> None:
    """Dừng process để Render tự động khởi động lại sạch sẽ."""
    print(f"🔥 [Watchdog] {reason} — TỰ ĐỘNG RESTART!", flush=True)
    # Fallback cưỡng bức sau 10s nếu SIGTERM bị kẹt do thread/socket treo
    def _force_exit():
        time.sleep(10)
        os._exit(1)

    threading.Thread(target=_force_exit, name="watchdog-force-exit", daemon=True).start()
    os.kill(os.getpid(), signal.SIGTERM)


def _get_socket_rx_age(target_bot) -> float | None:
    """Đọc số giây kể từ lần cuối nhận gói tin / HEARTBEAT_ACK từ Discord Gateway.

    Đọc trực tiếp từ KeepAliveHandler._last_recv / _last_ack của discord.py
    (0 chi phí CPU/RAM, phát hiện chính xác WebSocket half-open zombie).
    """
    ws = getattr(target_bot, "ws", None)
    if ws is None:
        return None
    ka = getattr(ws, "_keep_alive", None)
    if ka is None:
        return None
    timestamps = [
        val
        for val in (getattr(ka, "_last_recv", None), getattr(ka, "_last_ack", None))
        if isinstance(val, (int, float)) and math.isfinite(val)
    ]
    if not timestamps:
        return None
    return max(0.0, time.perf_counter() - max(timestamps))


def _attempt_soft_heal(target_bot) -> bool:
    """Nấc 1: Đóng WebSocket (code 4000) để discord.py tự nối lại không cần restart container."""
    ws = getattr(target_bot, "ws", None)
    loop = getattr(target_bot, "loop", None)
    if ws is None or loop is None or not hasattr(ws, "close"):
        return False
    try:
        print("🩺 [Watchdog] Thử Soft Heal (đóng & nối lại WebSocket Discord)...", flush=True)
        asyncio.run_coroutine_threadsafe(ws.close(code=4000), loop)
        return True
    except Exception as exc:
        print(f"⚠️ [Watchdog] Soft Heal không thực hiện được: {exc}", flush=True)
        return False


def _is_gateway_unhealthy(
    target_bot,
    *,
    rx_age_s: float | None = None,
    dead_threshold: float = GATEWAY_DEAD_THRESHOLD,
) -> bool:
    """Kiểm tra Discord Gateway có đang đứt/kẹt/zombie không (bắt cả NaN, inf & im lặng socket)."""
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
    if rx_age_s is not None and rx_age_s >= dead_threshold:
        return True
    return False


def _gateway_watchdog_loop(
    target_bot,
    stop_event: threading.Event,
    *,
    check_interval: float = WATCHDOG_CHECK_INTERVAL,
    dead_threshold: float = GATEWAY_DEAD_THRESHOLD,
    hard_threshold: float | None = None,
) -> None:
    """Giám sát đồng thời Event Loop, Discord Gateway và nhịp nhận WebSocket từ OS thread riêng."""
    effective_hard = (
        hard_threshold
        if hard_threshold is not None
        else (
            GATEWAY_HARD_RESTART_THRESHOLD
            if dead_threshold == GATEWAY_DEAD_THRESHOLD
            else dead_threshold * 2.0
        )
    )
    loop_tick = {"t": time.monotonic()}
    gw_dead_since: float | None = None
    soft_heal_attempted = False

    metrics = getattr(target_bot, "_health_metrics", None)
    if not isinstance(metrics, dict):
        metrics = {"loop_lag_s": 0.0, "rx_age_s": None, "healthy": False, "soft_heals": 0}
        try:
            target_bot._health_metrics = metrics
        except Exception:
            pass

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
        loop_lag = max(0.0, now - loop_tick["t"])
        rx_age = _get_socket_rx_age(target_bot)
        unhealthy = _is_gateway_unhealthy(
            target_bot, rx_age_s=rx_age, dead_threshold=dead_threshold
        )

        metrics["loop_lag_s"] = round(loop_lag, 2)
        metrics["rx_age_s"] = round(rx_age, 1) if rx_age is not None else None
        metrics["healthy"] = (not unhealthy) and (loop_lag < min(60.0, dead_threshold))

        # 1. Event Loop bị treo/block → Soft Heal không chạy được, phải Hard Restart ngay
        if loop_lag >= dead_threshold:
            _trigger_restart(f"Event loop treo {loop_lag:.0f}s")
            return

        # 2. Discord Gateway đứt / NaN / inf / half-open zombie (im lặng socket)
        if unhealthy:
            if gw_dead_since is None:
                if rx_age is not None and rx_age >= dead_threshold:
                    gw_dead_since = now - rx_age
                else:
                    gw_dead_since = getattr(target_bot, "_gateway_disconnected_since", None) or now
            dead_for = now - gw_dead_since

            if dead_for >= dead_threshold and not soft_heal_attempted:
                soft_heal_attempted = True
                if _attempt_soft_heal(target_bot):
                    metrics["soft_heals"] = int(metrics.get("soft_heals", 0)) + 1
                    continue

            if dead_for >= effective_hard:
                _trigger_restart(f"Gateway Discord mất kết nối {dead_for:.0f}s")
                return
        else:
            gw_dead_since = None
            soft_heal_attempted = False


@bot.event
async def on_disconnect():
    if bot._gateway_disconnected_since is None:
        bot._gateway_disconnected_since = time.monotonic()
        print("⚠️ [Watchdog] Mất kết nối gateway Discord. Bắt đầu đếm ngược tự phục hồi...")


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
    bot._health_metrics["healthy"] = True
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
