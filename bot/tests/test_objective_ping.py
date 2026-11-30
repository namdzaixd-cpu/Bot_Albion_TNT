import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

import cogs.objective_ping as obj_ping


def test_parse_countdown_seconds_formats():
    assert obj_ping.parse_countdown_seconds("15") == 900
    assert obj_ping.parse_countdown_seconds("15m") == 900
    assert obj_ping.parse_countdown_seconds("15p") == 900
    assert obj_ping.parse_countdown_seconds("90s") == 90
    assert obj_ping.parse_countdown_seconds("1h20") == 4800
    assert obj_ping.parse_countdown_seconds("1h 20m 10s") == 4810
    assert obj_ping.parse_countdown_seconds("12:30") == 750
    assert obj_ping.parse_countdown_seconds("1:05:00") == 3900
    assert obj_ping.parse_countdown_seconds("0") is None
    assert obj_ping.parse_countdown_seconds("") is None
    assert obj_ping.parse_countdown_seconds("abc") is None


def test_objectives_and_quality_tier_choices():
    assert "spider" not in obj_ping.OBJECTIVES
    assert "chest" in obj_ping.OBJECTIVES
    assert obj_ping.OBJECTIVES["chest"]["kind"] == "chest"
    assert "outpost" in obj_ping.OBJECTIVES
    assert "castle_outpost" in obj_ping.OBJECTIVES
    assert obj_ping.OBJECTIVES["outpost"]["row"] == 1
    assert obj_ping.OBJECTIVES["castle_outpost"]["row"] == 1
    assert len(obj_ping.OBJECTIVES) == 10
    assert [t["label"] for t in obj_ping.NODE_TIERS] == ["4.4", "5.4", "6.4", "7.4", "8.4"]
    assert [c["label"] for c in obj_ping.CHEST_SIZES] == ["Small", "Medium", "Large"]
    assert [q["label"] for q in obj_ping.OBJECT_QUALITIES] == ["Xanh lá", "Xanh dương", "Tím", "Vàng"]


def test_build_alert_embed_opened_state_and_large_tier():
    exp = int(datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc).timestamp())
    counting = obj_ping.build_alert_embed(
        "core", "Sunfang Ravine", exp, "<@1>", "🟡 Vàng", "5 địch", opened=False, tier_color=0xF1C40F
    )
    assert counting.description == "## 🟡 Vàng"
    assert counting.color.value == 0xF1C40F
    assert "<t:" in "\n".join(f.value for f in counting.fields)

    opened = obj_ping.build_alert_embed(
        "wood", "Sunfang Ravine", exp, "<@1>", "⚪ Tier 8.4", "5 địch", opened=True, tier_color=0xECF0F1
    )
    assert "OBJECT ĐÃ MỞ" in opened.title
    assert opened.description == "## ⚪ Tier 8.4"
    assert "Object đã mở" in "\n".join(f.value for f in opened.fields)


def test_publish_sticky_1_channel_and_2_channel_modes():
    async def run():
        saved = {}
        bot = mock.Mock()
        cog = obj_ping.ObjectivePingCog(bot)
        cog._loaded = True

        # Chế độ 1 kênh (Sticky): xóa panel cũ và gửi panel mới
        chan1 = mock.Mock(id=100, mention="<#100>")
        old_partial = mock.Mock()
        old_partial.delete = mock.AsyncMock()
        chan1.get_partial_message.return_value = old_partial
        chan1.send = mock.AsyncMock(side_effect=[SimpleNamespace(id=501), SimpleNamespace(id=502)])
        bot.get_channel.return_value = chan1

        cog._config = {
            "panel_channel_id": 100,
            "panel_message_id": 400,
            "alert_channel_id": 100,
            "ping_role_id": 777,
            "active_pings": [],
        }

        interaction = mock.Mock()
        interaction.user = SimpleNamespace(mention="<@1>")
        interaction.channel = chan1
        interaction.edit_original_response = mock.AsyncMock()

        async def fake_save(data, path):
            saved.clear()
            saved.update(data)
            return True

        with mock.patch.object(obj_ping, "save_json_async", new=mock.AsyncMock(side_effect=fake_save)):
            await cog.publish_objective(interaction, "outpost", 600, "Map A")
            old_partial.delete.assert_awaited_once()
            assert chan1.send.await_count == 2
            assert saved["panel_message_id"] == 502
            assert len(saved["active_pings"]) == 1

            # Chế độ 2 kênh: không xóa/gửi lại panel
            chan2 = mock.Mock(id=200, mention="<#200>")
            chan2.send = mock.AsyncMock(return_value=SimpleNamespace(id=601))
            bot.get_channel.return_value = chan2
            cog._config["alert_channel_id"] = 200
            await cog.publish_objective(interaction, "castle_outpost", 600, "Map B")
            assert chan2.send.await_count == 1
            assert saved["panel_message_id"] == 502

    asyncio.run(run())


def test_process_expired_once_marks_object_opened():
    async def run():
        bot = mock.Mock()
        msg = mock.Mock()
        msg.embeds = [mock.Mock()]
        msg.edit = mock.AsyncMock()
        chan = mock.Mock()
        chan.fetch_message = mock.AsyncMock(return_value=msg)
        bot.get_channel.return_value = chan

        cog = obj_ping.ObjectivePingCog(bot)
        cog._loaded = True
        cog._config = {
            "panel_channel_id": 100,
            "panel_message_id": 200,
            "alert_channel_id": 100,
            "ping_role_id": None,
            "active_pings": [
                {
                    "channel_id": 100,
                    "message_id": 300,
                    "obj_key": "chest",
                    "location": "Map X",
                    "tier_or_color": "🟡 Large",
                    "note": "",
                    "reporter_mention": "<@1>",
                    "expires_at": 1000,
                }
            ],
        }

        with mock.patch.object(obj_ping, "save_json_async", new=mock.AsyncMock(return_value=True)):
            wait = await cog._process_expired_once(now_ts=1005)
            assert wait is None
            msg.edit.assert_awaited_once()
            edited_embed = msg.edit.call_args.kwargs["embed"]
            assert "OBJECT ĐÃ MỞ" in edited_embed.title
            assert cog._config["active_pings"] == []

    asyncio.run(run())
