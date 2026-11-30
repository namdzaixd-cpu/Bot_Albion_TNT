import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

import cogs.utc_clock as utc_clock


def test_next_maintenance_timestamp_before_and_after_23_utc():
    before = datetime(2026, 11, 30, 22, 59, 0, tzinfo=timezone.utc)
    expected_today = int(datetime(2026, 11, 30, 23, 0, 0, tzinfo=timezone.utc).timestamp())
    assert utc_clock.next_maintenance_timestamp(before) == expected_today

    exact = datetime(2026, 11, 30, 23, 0, 0, tzinfo=timezone.utc)
    expected_tomorrow = int(datetime(2026, 12, 1, 23, 0, 0, tzinfo=timezone.utc).timestamp())
    assert utc_clock.next_maintenance_timestamp(exact) == expected_tomorrow

    after = datetime(2026, 11, 30, 23, 30, 0, tzinfo=timezone.utc)
    assert utc_clock.next_maintenance_timestamp(after) == expected_tomorrow


def test_format_presence_and_clock_embed():
    now = datetime(2026, 11, 30, 3, 25, 12, tzinfo=timezone.utc)
    assert utc_clock.format_presence_text(now) == "🕒 03:25 UTC"

    embed = utc_clock.build_clock_embed(now)
    assert embed.description is not None
    assert "# 🕒 UTC : 03:25" in embed.description
    assert "30/11/2026" in embed.description
    assert "Đếm ngược giờ bảo trì" in embed.description
    assert "<t:" in embed.description and ":R>" in embed.description


def test_tick_once_updates_presence_and_panel_once_per_minute():
    async def run():
        bot = mock.Mock()
        bot.change_presence = mock.AsyncMock()
        partial_msg = mock.Mock()
        partial_msg.edit = mock.AsyncMock()
        channel = mock.Mock()
        channel.get_partial_message.return_value = partial_msg
        bot.get_channel.return_value = channel

        cog = utc_clock.UtcClockCog(bot)
        cog._loaded = True
        cog._config = {"presence_enabled": True, "channel_id": 111, "message_id": 222}

        t1 = datetime(2026, 11, 30, 3, 25, 5, tzinfo=timezone.utc)
        t1_same_min = datetime(2026, 11, 30, 3, 25, 45, tzinfo=timezone.utc)
        t2 = datetime(2026, 11, 30, 3, 26, 1, tzinfo=timezone.utc)

        await cog._tick_once(t1)
        await cog._tick_once(t1_same_min)
        assert bot.change_presence.await_count == 1
        assert partial_msg.edit.await_count == 1

        await cog._tick_once(t2)
        assert bot.change_presence.await_count == 2
        assert partial_msg.edit.await_count == 2

    asyncio.run(run())


def test_panel_and_remove_commands_persist_config():
    async def run():
        saved = {}
        bot = mock.Mock()
        bot.change_presence = mock.AsyncMock()
        cog = utc_clock.UtcClockCog(bot)

        sent_msg = SimpleNamespace(id=999)
        target_channel = mock.Mock(id=555, mention="<#555>")
        target_channel.send = mock.AsyncMock(return_value=sent_msg)

        interaction = mock.Mock()
        interaction.user = mock.Mock()
        interaction.channel = target_channel
        interaction.response.defer = mock.AsyncMock()
        interaction.edit_original_response = mock.AsyncMock()

        async def fake_load(path, default):
            return default()

        async def fake_save(data, path):
            saved.clear()
            saved.update(data)
            return True

        with (
            mock.patch.object(utc_clock, "is_officer", return_value=True),
            mock.patch.object(utc_clock, "load_json_async", new=mock.AsyncMock(side_effect=fake_load)),
            mock.patch.object(utc_clock, "save_json_async", new=mock.AsyncMock(side_effect=fake_save)),
        ):
            await cog.panel_cmd.callback(cog, interaction, channel=None)
            assert saved["channel_id"] == 555
            assert saved["message_id"] == 999

            await cog.remove_cmd.callback(cog, interaction)
            assert saved["channel_id"] is None
            assert saved["message_id"] is None

            choice_off = SimpleNamespace(value="off")
            await cog.presence_cmd.callback(cog, interaction, state=choice_off)
            assert saved["presence_enabled"] is False
            bot.change_presence.assert_awaited_once_with(activity=None)

    asyncio.run(run())
