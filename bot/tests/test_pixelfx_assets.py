"""Unit tests for PixelFX Application Emojis and Embed Thumbnails integration."""
import asyncio
from datetime import datetime, timezone
from unittest import mock

import discord

from cogs import objective_ping as obj_ping
from core import pixelfx_assets as pfx


def test_emoji_map_loaded_all_24_animated_emojis():
    assert len(pfx._EMOJI_MAP) == 24
    for name, entry in pfx._EMOJI_MAP.items():
        assert str(entry["id"]).isdigit(), f"Invalid snowflake ID for {name}"
        assert entry["animated"] is True


def test_emoji_markup_and_button_emoji_with_safe_fallback():
    markup = pfx.emoji_markup("obj_core_gold", "🟡")
    assert markup.startswith("<a:obj_core_gold:") and markup.endswith(">")

    pe = pfx.button_emoji("obj_vortex_purple", "🟣")
    assert isinstance(pe, discord.PartialEmoji)
    assert pe.name == "obj_vortex_purple"
    assert pe.animated is True

    # Unknown name falls back cleanly without raising
    assert pfx.emoji_markup("nonexistent_fx_name", "🔥") == "🔥"
    assert pfx.button_emoji("nonexistent_fx_name", "🔥") == "🔥"


def test_objective_asset_and_massing_role_mappers():
    assert pfx.objective_asset_name("chest", "🟢 Small") == "obj_chest_green"
    assert pfx.objective_asset_name("chest", "🔵 Medium") == "obj_chest_blue"
    assert pfx.objective_asset_name("chest", "🟡 Large") == "obj_chest_gold"
    assert pfx.objective_asset_name("core", "🟣 Tím") == "obj_core_purple"
    assert pfx.objective_asset_name("vortex", "🟡 Vàng") == "obj_vortex_gold"
    assert pfx.objective_asset_name("ore", "🔵 Tier 4.4") == "obj_node_blue"
    assert pfx.objective_asset_name("wood", "⚪ Tier 8.4") == "obj_node_gold"

    assert pfx.massing_role_asset_name("Main Tank") == "role_tank_cleave"
    assert pfx.massing_role_asset_name("Healer") == "role_healer_ring"
    assert pfx.massing_role_asset_name("Support / Arcane") == "role_support_frost"
    assert pfx.massing_role_asset_name("DPS Clap") == "role_dps_fire"
    assert pfx.massing_role_asset_name("Scout") is None


def test_objective_ping_embed_thumbnail_and_panel_animated_buttons():
    exp = int(datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc).timestamp())
    embed = obj_ping.build_alert_embed("vortex", "Sunfang", exp, "<@1>", "🟣 Tím")
    assert embed.thumbnail.url is not None
    assert embed.thumbnail.url.endswith("/obj_vortex_purple.gif")

    panel_embed = obj_ping.build_panel_embed()
    assert panel_embed.thumbnail.url is not None
    assert panel_embed.thumbnail.url.endswith("/obj_core_gold.gif")

    async def check_views():
        cog = obj_ping.ObjectivePingCog(mock.Mock())
        panel = obj_ping.ObjectivePanelView(cog)
        by_id = {item.custom_id: item for item in panel.children}
        assert isinstance(by_id["objping:btn:core"].emoji, discord.PartialEmoji)
        assert by_id["objping:btn:core"].emoji.animated is True
        assert isinstance(by_id["objping:btn:vortex"].emoji, discord.PartialEmoji)
        assert isinstance(by_id["objping:btn:chest"].emoji, discord.PartialEmoji)

    asyncio.run(check_views())
