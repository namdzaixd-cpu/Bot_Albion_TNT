"""
pixelfx_assets.py — Helper map 24 Animated Emojis (Application Emojis) và
Embed Thumbnail GIF (256x256) xuất từ pixelfx cho Bot_Albion_TNC.

Luôn có fallback an toàn về emoji Unicode cũ nếu chưa upload hoặc chạy offline/test.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

import discord

DEFAULT_THUMBNAIL_BASE_URL = (
    "https://raw.githubusercontent.com/namdzaixd-cpu/Bot_Albion_TNT/main/"
    "image/pixelfx_pack/thumbnails"
)
EMOJI_MAP_PATH = Path(__file__).resolve().with_name("pixelfx_emoji_map.json")


def _load_emoji_map(path: Path = EMOJI_MAP_PATH) -> dict[str, dict]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        emojis = raw.get("emojis", {})
        if isinstance(emojis, dict):
            return emojis
    except Exception:
        pass
    return {}


_EMOJI_MAP: dict[str, dict] = _load_emoji_map()


def emoji_markup(name: str, fallback: str = "") -> str:
    """Trả chuỗi '<a:name:id>' dùng trong Embed/Text, hoặc fallback Unicode."""
    entry = _EMOJI_MAP.get(name)
    if not entry or not entry.get("id"):
        return fallback
    prefix = "a" if entry.get("animated", True) else ""
    return f"<{prefix}:{name}:{entry['id']}>"


def button_emoji(name: str, fallback: str) -> discord.PartialEmoji | str:
    """Trả PartialEmoji dùng cho Button/SelectOption, hoặc fallback Unicode."""
    entry = _EMOJI_MAP.get(name)
    if not entry or not entry.get("id"):
        return fallback
    try:
        return discord.PartialEmoji(
            name=name,
            id=int(entry["id"]),
            animated=bool(entry.get("animated", True)),
        )
    except Exception:
        return fallback


def thumbnail_url(name: str) -> str:
    """Trả URL tĩnh của Thumbnail GIF 256x256 để gắn vào embed.set_thumbnail(url=...)."""
    base = os.getenv("PIXELFX_THUMBNAIL_BASE_URL", DEFAULT_THUMBNAIL_BASE_URL).strip() or DEFAULT_THUMBNAIL_BASE_URL
    return f"{base.rstrip('/')}/{name}.gif"


def _detect_rarity(tier_or_color: str, default: str = "gold") -> str:
    text = (tier_or_color or "").lower()
    if any(k in text for k in ("vàng", "vang", "gold", "large", "7.4", "8.4")):
        return "gold"
    if any(k in text for k in ("tím", "tim", "purple", "6.4")):
        return "purple"
    if any(k in text for k in ("xanh dương", "xanh duong", "blue", "medium", "4.4")):
        return "blue"
    if any(k in text for k in ("xanh lá", "xanh la", "green", "small", "5.4")):
        return "green"
    return default


def objective_asset_name(obj_key: str, tier_or_color: str = "") -> str:
    """Map loại Objective + phẩm chất/kích cỡ/tier sang tên asset PixelFX tương ứng."""
    key = (obj_key or "").lower()
    if key == "chest":
        return f"obj_chest_{_detect_rarity(tier_or_color, default='gold')}"
    if key in ("wood", "ore", "fiber", "hide", "stone"):
        return f"obj_node_{_detect_rarity(tier_or_color, default='gold')}"
    if key == "vortex":
        return f"obj_vortex_{_detect_rarity(tier_or_color, default='purple')}"
    # core, outpost, castle_outpost
    default_q = "green" if key == "core" else "gold"
    return f"obj_core_{_detect_rarity(tier_or_color, default=default_q)}"


def massing_role_asset_name(role_name: str) -> Optional[str]:
    """Map tên Role Massing (Tank / Healer / Support / DPS) sang tên Animated Emoji PixelFX."""
    text = (role_name or "").strip().lower()
    if not text:
        return None
    if any(k in text for k in ("tank", "engage", "caller", "front")):
        return "role_tank_cleave"
    if any(k in text for k in ("heal", "holy", "nature", "hồi máu", "hoi mau")):
        return "role_healer_ring"
    if any(k in text for k in ("support", "supp", "arcane", "frost", "cc", "def", "locus", "enigmatic", "oath", "rootbound")):
        return "role_support_frost"
    if any(k in text for k in ("dps", "fire", "clap", "bomb", "pierce", "brawl", "kite", "melee", "range")):
        return "role_dps_fire"
    return None
