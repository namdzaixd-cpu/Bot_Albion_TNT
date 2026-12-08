"""Regression tests for anti-sleep keepalive, OS-thread watchdog, DB thread-safety, and error handling."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading
import time
from types import SimpleNamespace
from unittest import mock

import discord
from discord import app_commands

import main as bot_main
from cogs import sync as sync_cog
from core import db, system_logger, webserver


# ------------------------------------------------------------------ webserver


def test_health_endpoint_reports_readiness_and_handles_nan_latency(monkeypatch):
    client = webserver.app.test_client()

    monkeypatch.setattr(
        webserver,
        "bot_instance",
        SimpleNamespace(is_ready=lambda: True, latency=0.1234),
    )
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("Cache-Control") == "no-store"
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["ready"] is True
    assert data["latency_ms"] == 123

    # HEAD must also return 200
    assert client.head("/health").status_code == 200

    # Disconnected / NaN latency -> ready=False, latency_ms=None
    monkeypatch.setattr(
        webserver,
        "bot_instance",
        SimpleNamespace(is_ready=lambda: False, latency=float("nan")),
    )
    data_nan = client.get("/health").get_json()
    assert data_nan["ready"] is False
    assert data_nan["latency_ms"] is None


def test_self_ping_url_resolution_priority(monkeypatch):
    for var in ("SELF_PING_URL", "RENDER_EXTERNAL_URL", "RENDER_EXTERNAL_HOSTNAME"):
        monkeypatch.delenv(var, raising=False)
    assert webserver._resolve_self_ping_url() is None

    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "bot-albion-tnc.onrender.com")
    assert webserver._resolve_self_ping_url() == "https://bot-albion-tnc.onrender.com/health"

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://custom.onrender.com/")
    assert webserver._resolve_self_ping_url() == "https://custom.onrender.com/health"

    monkeypatch.setenv("SELF_PING_URL", "https://override.example/ping")
    assert webserver._resolve_self_ping_url() == "https://override.example/ping"


def test_self_ping_loops_tolerates_errors_and_stops_cleanly(monkeypatch):
    monkeypatch.setenv("SELF_PING_URL", "https://bot.example/health")
    calls = []
    stop = threading.Event()

    def fake_ping(url, timeout=10):
        calls.append(url)
        if len(calls) == 1:
            raise OSError("temporary network blip")
        stop.set()
        return 200

    monkeypatch.setattr(webserver, "_ping_once", fake_ping)
    webserver._self_ping(stop_event=stop, interval=0.01)
    assert calls == ["https://bot.example/health", "https://bot.example/health"]


def test_keep_alive_uses_daemon_threads(monkeypatch):
    created = []

    class DummyThread:
        def __init__(self, target=None, name=None, daemon=None):
            self.target = target
            self.name = name
            self.daemon = daemon
            self._alive = False
            created.append(self)

        def start(self):
            self._alive = True

        def is_alive(self):
            return self._alive

    monkeypatch.setattr(webserver, "Thread", DummyThread)
    monkeypatch.setattr(webserver, "_server_thread", None)
    monkeypatch.setattr(webserver, "_self_ping_thread", None)

    webserver.keep_alive(SimpleNamespace(is_ready=lambda: True, latency=0.1))
    assert len(created) == 2
    assert all(t.daemon is True for t in created)


# ------------------------------------------------------------------- watchdog


def test_is_gateway_unhealthy_catches_nan_inf_and_disconnect():
    healthy = SimpleNamespace(is_ready=lambda: True, latency=0.15, _gateway_disconnected_since=None)
    assert bot_main._is_gateway_unhealthy(healthy) is False

    ws_none_nan = SimpleNamespace(is_ready=lambda: True, latency=float("nan"), _gateway_disconnected_since=None)
    assert bot_main._is_gateway_unhealthy(ws_none_nan) is True

    inf_lat = SimpleNamespace(is_ready=lambda: True, latency=float("inf"), _gateway_disconnected_since=None)
    assert bot_main._is_gateway_unhealthy(inf_lat) is True

    not_ready = SimpleNamespace(is_ready=lambda: False, latency=0.1, _gateway_disconnected_since=None)
    assert bot_main._is_gateway_unhealthy(not_ready) is True

    disconnected = SimpleNamespace(is_ready=lambda: True, latency=0.1, _gateway_disconnected_since=time.monotonic())
    assert bot_main._is_gateway_unhealthy(disconnected) is True


def test_watchdog_triggers_restart_on_nan_gateway(monkeypatch):
    restarts = []
    monkeypatch.setattr(bot_main, "_trigger_restart", restarts.append)

    fake_loop = SimpleNamespace(call_soon_threadsafe=lambda fn: fn())
    fake_bot = SimpleNamespace(
        loop=fake_loop,
        is_closed=lambda: False,
        is_ready=lambda: True,
        latency=float("nan"),
        _gateway_disconnected_since=None,
    )
    stop = threading.Event()
    bot_main._gateway_watchdog_loop(fake_bot, stop, check_interval=0.02, dead_threshold=0.05)
    assert len(restarts) == 1
    assert "Gateway Discord" in restarts[0]


def test_watchdog_triggers_restart_on_frozen_event_loop(monkeypatch):
    restarts = []
    monkeypatch.setattr(bot_main, "_trigger_restart", restarts.append)

    # Event loop accepts callbacks but never executes them (frozen/blocked)
    fake_loop = SimpleNamespace(call_soon_threadsafe=lambda fn: None)
    fake_bot = SimpleNamespace(
        loop=fake_loop,
        is_closed=lambda: False,
        is_ready=lambda: True,
        latency=0.05,
        _gateway_disconnected_since=None,
    )
    stop = threading.Event()
    bot_main._gateway_watchdog_loop(fake_bot, stop, check_interval=0.02, dead_threshold=0.05)
    assert len(restarts) == 1
    assert "Event loop treo" in restarts[0]


def test_global_app_command_error_handler_responds_safely():
    async def run():
        # Case 1: not yet deferred -> response.send_message
        inter1 = SimpleNamespace(
            command=SimpleNamespace(qualified_name="testcmd"),
            response=SimpleNamespace(is_done=lambda: False, send_message=mock.AsyncMock()),
            followup=SimpleNamespace(send=mock.AsyncMock()),
        )
        await bot_main.on_app_command_error(inter1, app_commands.AppCommandError("boom"))
        inter1.response.send_message.assert_awaited_once()
        inter1.followup.send.assert_not_awaited()

        # Case 2: already deferred -> followup.send
        inter2 = SimpleNamespace(
            command=SimpleNamespace(qualified_name="testcmd"),
            response=SimpleNamespace(is_done=lambda: True, send_message=mock.AsyncMock()),
            followup=SimpleNamespace(send=mock.AsyncMock()),
        )
        await bot_main.on_app_command_error(inter2, app_commands.AppCommandError("boom"))
        inter2.followup.send.assert_awaited_once()
        inter2.response.send_message.assert_not_awaited()

    asyncio.run(run())


# ------------------------------------------------------------ db thread-safety


def test_db_get_client_isolates_per_thread(monkeypatch):
    monkeypatch.setattr(db, "_client", None)
    created = []

    def fake_create():
        obj = object()
        created.append(obj)
        return obj

    monkeypatch.setattr(db, "_create_client_instance", fake_create)

    def worker():
        db._reset_thread_client()
        c1 = db.get_client()
        c2 = db.get_client()
        assert c1 is c2
        return c1

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker)
        f2 = pool.submit(worker)
        c_a, c_b = f1.result(timeout=2), f2.result(timeout=2)

    assert c_a is not c_b
    assert len(created) == 2


def test_db_resets_thread_client_on_errno11_and_retries(monkeypatch):
    monkeypatch.setattr(db, "_client", None)
    db._reset_thread_client()

    created_clients = []

    class FakeQuery:
        def __init__(self, idx):
            self.idx = idx

        def select(self, *a, **k):
            return self

        def eq(self, *a, **k):
            return self

        def maybe_single(self):
            return self

        def execute(self):
            if self.idx == 1:
                raise OSError(11, "Resource temporarily unavailable")
            return SimpleNamespace(data={"ok": True}, error=None)

    class FakeClient:
        def __init__(self, idx):
            self.idx = idx

        def table(self, name):
            return FakeQuery(self.idx)

    def fake_create():
        c = FakeClient(len(created_clients) + 1)
        created_clients.append(c)
        return c

    monkeypatch.setattr(db, "_create_client_instance", fake_create)
    monkeypatch.setattr(db.time, "sleep", lambda _: None)

    data, err = db.safe_select("json_storage", filters={"file_name": "x"}, single=True)
    assert err is None
    assert data == {"ok": True}
    assert len(created_clients) == 2  # client 1 reset on Errno 11, client 2 succeeded
    db._reset_thread_client()


# --------------------------------------------------------------- sync & logger


def test_sync_skips_unchanged_channel_updates_and_runs_initial_sync_once(monkeypatch):
    calls = []

    async def fake_async_execute(builder, retries=1):
        calls.append((builder, retries))
        return SimpleNamespace(data=[]), None

    monkeypatch.setattr(sync_cog, "async_execute", fake_async_execute)
    monkeypatch.setattr(sync_cog, "GUILD_ID", 123)

    async def run():
        guild = SimpleNamespace(
            id=123,
            channels=[SimpleNamespace(id=1, name="general", type="text")],
            roles=[SimpleNamespace(id=2, name="Member", color="#ffffff")],
        )
        cog = sync_cog.Sync(SimpleNamespace(get_guild=lambda gid: guild))

        # on_ready twice -> only runs batch sync once
        await cog.on_ready()
        first_count = len(calls)
        assert first_count == 3  # guild_config + batch channels + batch roles
        await cog.on_ready()
        assert len(calls) == first_count

        # Unchanged channel update -> skipped
        ch_same = SimpleNamespace(id=1, name="general", type="text", guild=guild)
        await cog.on_guild_channel_update(ch_same, ch_same)
        assert len(calls) == first_count

        # Renamed channel -> upserted
        ch_renamed = SimpleNamespace(id=1, name="general-2", type="text", guild=guild)
        await cog.on_guild_channel_update(ch_same, ch_renamed)
        assert len(calls) == first_count + 1

    asyncio.run(run())


def test_system_logger_caps_queue_size():
    system_logger.SystemLogger.log_queue.clear()
    for i in range(system_logger.SystemLogger.MAX_QUEUE_SIZE + 100):
        system_logger.SystemLogger.add_log("INFO", "test", f"msg-{i}")
    assert len(system_logger.SystemLogger.log_queue) == system_logger.SystemLogger.MAX_QUEUE_SIZE
    assert system_logger.SystemLogger.log_queue[-1]["message"].endswith(
        str(system_logger.SystemLogger.MAX_QUEUE_SIZE + 99)
    )
    system_logger.SystemLogger.log_queue.clear()


# ------------------------------------------- zero-touch self-healing (Phase B)


def test_health_endpoint_detects_half_open_zombie_via_rx_age(monkeypatch):
    client = webserver.app.test_client()
    now_pc = time.perf_counter()

    # Healthy live WebSocket (last ACK 5s ago)
    healthy_bot = SimpleNamespace(
        is_ready=lambda: True,
        latency=0.12,
        _gateway_disconnected_since=None,
        _health_metrics={"loop_lag_s": 0.02, "soft_heals": 1},
        ws=SimpleNamespace(_keep_alive=SimpleNamespace(_last_recv=now_pc - 5.0, _last_ack=now_pc - 5.0)),
    )
    monkeypatch.setattr(webserver, "bot_instance", healthy_bot)
    d_ok = client.get("/health").get_json()
    assert d_ok["healthy"] is True
    assert d_ok["soft_heals"] == 1
    assert d_ok["rx_age_s"] is not None and d_ok["rx_age_s"] < 15

    # Half-open zombie (ready=True, finite latency, but 210s silent socket!)
    zombie_bot = SimpleNamespace(
        is_ready=lambda: True,
        latency=0.12,
        _gateway_disconnected_since=None,
        _health_metrics={"loop_lag_s": 0.02, "soft_heals": 0},
        ws=SimpleNamespace(_keep_alive=SimpleNamespace(_last_recv=now_pc - 210.0, _last_ack=now_pc - 210.0)),
    )
    monkeypatch.setattr(webserver, "bot_instance", zombie_bot)
    d_zombie = client.get("/health").get_json()
    assert d_zombie["ready"] is True
    assert d_zombie["healthy"] is False
    assert d_zombie["rx_age_s"] >= 209.0


def test_watchdog_soft_heal_recovers_without_hard_restart(monkeypatch):
    restarts = []
    soft_heals = []
    monkeypatch.setattr(bot_main, "_trigger_restart", restarts.append)

    stop = threading.Event()
    state = {"ready": False, "ticks": 0}

    def fake_soft_heal(target_bot):
        soft_heals.append(True)
        # Simulate soft heal restoring gateway health
        state["ready"] = True
        return True

    monkeypatch.setattr(bot_main, "_attempt_soft_heal", fake_soft_heal)

    def fake_call_soon(fn):
        fn()
        state["ticks"] += 1
        if state["ticks"] >= 10:
            stop.set()

    fake_bot = SimpleNamespace(
        loop=SimpleNamespace(call_soon_threadsafe=fake_call_soon),
        is_closed=lambda: False,
        is_ready=lambda: state["ready"],
        latency=0.05,
        _gateway_disconnected_since=None,
        _health_metrics={"loop_lag_s": 0.0, "rx_age_s": None, "healthy": False, "soft_heals": 0},
    )
    bot_main._gateway_watchdog_loop(
        fake_bot, stop, check_interval=0.02, dead_threshold=0.08, hard_threshold=0.25
    )
    assert len(soft_heals) == 1
    assert fake_bot._health_metrics["soft_heals"] == 1
    assert restarts == []


def test_watchdog_escalates_from_soft_heal_to_hard_restart(monkeypatch):
    restarts = []
    soft_heals = []
    monkeypatch.setattr(bot_main, "_trigger_restart", restarts.append)
    monkeypatch.setattr(bot_main, "_attempt_soft_heal", lambda tb: (soft_heals.append(True) or True))

    fake_bot = SimpleNamespace(
        loop=SimpleNamespace(call_soon_threadsafe=lambda fn: fn()),
        is_closed=lambda: False,
        is_ready=lambda: False,
        latency=0.05,
        _gateway_disconnected_since=None,
        _health_metrics={"loop_lag_s": 0.0, "rx_age_s": None, "healthy": False, "soft_heals": 0},
    )
    stop = threading.Event()
    bot_main._gateway_watchdog_loop(
        fake_bot, stop, check_interval=0.02, dead_threshold=0.08, hard_threshold=0.16
    )
    assert len(soft_heals) == 1
    assert len(restarts) == 1
    assert "Gateway Discord" in restarts[0]


def test_smart_slash_sync_skips_when_signature_unchanged(monkeypatch):
    monkeypatch.delenv("FORCE_COMMAND_SYNC", raising=False)
    stored = {}

    async def fake_load(path, default):
        return stored.get("data", default())

    async def fake_save(data, path):
        stored["data"] = dict(data)
        return True

    monkeypatch.setattr(bot_main, "load_json_async", fake_load)
    monkeypatch.setattr(bot_main, "save_json_async", fake_save)

    class FakeCmd:
        def __init__(self, name):
            self.name = name

        def to_dict(self, tree=None):
            return {"name": self.name, "type": 1}

    cmds = [FakeCmd("ping"), FakeCmd("aboutme")]
    sync_calls = []

    async def fake_sync(*, guild):
        sync_calls.append(guild.id)
        return cmds

    fake_tree = SimpleNamespace(
        get_commands=lambda *, guild: list(cmds),
        sync=fake_sync,
    )
    fake_bot = SimpleNamespace(tree=fake_tree)
    guild = discord.Object(id=12345)

    async def run():
        # 1st boot: no cache -> must sync
        assert await bot_main._sync_commands_if_needed(fake_bot, guild) is True
        assert len(sync_calls) == 1

        # 2nd boot: identical commands -> skipped!
        assert await bot_main._sync_commands_if_needed(fake_bot, guild) is False
        assert len(sync_calls) == 1

        # 3rd boot: command added -> must sync again!
        cmds.append(FakeCmd("newcmd"))
        assert await bot_main._sync_commands_if_needed(fake_bot, guild) is True
        assert len(sync_calls) == 2

        # 4th boot: FORCE_COMMAND_SYNC=1 -> must sync even if unchanged!
        monkeypatch.setenv("FORCE_COMMAND_SYNC", "1")
        assert await bot_main._sync_commands_if_needed(fake_bot, guild) is True
        assert len(sync_calls) == 3

    asyncio.run(run())


def test_stale_component_auto_recovery_only_replies_when_unhandled():
    async def run():
        # Handled interaction -> does NOT send fallback
        handled = SimpleNamespace(
            response=SimpleNamespace(is_done=lambda: True, send_message=mock.AsyncMock()),
        )
        assert await bot_main._handle_stale_component(handled, grace_seconds=0.01) is False
        handled.response.send_message.assert_not_awaited()

        # Stale unhandled button -> sends ephemeral guidance
        stale = SimpleNamespace(
            response=SimpleNamespace(is_done=lambda: False, send_message=mock.AsyncMock()),
        )
        assert await bot_main._handle_stale_component(stale, grace_seconds=0.01) is True
        stale.response.send_message.assert_awaited_once()
        assert stale.response.send_message.await_args.kwargs.get("ephemeral") is True

    asyncio.run(run())
