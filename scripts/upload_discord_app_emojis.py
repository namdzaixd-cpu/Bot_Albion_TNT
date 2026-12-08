#!/usr/bin/env python3
"""
Upload toàn bộ 24 Animated Emoji từ image/pixelfx_pack/emojis/*.gif lên
Discord Application Emojis của Bot (miễn phí tối đa 2.000 emoji, 0 tốn slot Nitro server)
và sinh file bản đồ ID: bot/core/pixelfx_emoji_map.json.

Chạy 1 lần (idempotent — bỏ qua emoji đã tồn tại trừ khi truyền --force):
    python scripts/upload_discord_app_emojis.py
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
EMOJI_DIR = REPO_ROOT / "image" / "pixelfx_pack" / "emojis"
MAP_FILE = REPO_ROOT / "bot" / "core" / "pixelfx_emoji_map.json"
API_BASE = "https://discord.com/api/v10"


def _api_request(method: str, path: str, token: str, payload: dict | None = None) -> dict:
    url = f"{API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": "TNC-PixelFX-EmojiUploader/1.0",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"

    for attempt in range(5):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 429 and attempt < 4:
                try:
                    retry_after = float(json.loads(body).get("retry_after", 2.0))
                except Exception:
                    retry_after = 2.0
                time.sleep(retry_after + 0.5)
                continue
            raise RuntimeError(f"Discord API {method} {path} -> HTTP {exc.code}: {body}") from exc
    raise RuntimeError(f"Discord API {method} {path} exceeded retries")


def main() -> int:
    force = "--force" in sys.argv
    load_dotenv(REPO_ROOT / ".env")
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        print("❌ Thiếu DISCORD_TOKEN trong .env")
        return 1
    if not EMOJI_DIR.is_dir():
        print(f"❌ Không tìm thấy thư mục emoji: {EMOJI_DIR}")
        return 1

    app = _api_request("GET", "/applications/@me", token)
    app_id = str(app["id"])
    print(f"🤖 App: {app.get('name')} (ID: {app_id})")

    existing_resp = _api_request("GET", f"/applications/{app_id}/emojis", token)
    existing: dict[str, dict] = {
        item["name"]: item for item in existing_resp.get("items", []) if item.get("name")
    }
    print(f"📦 Application Emojis hiện có: {len(existing)}")

    gif_files = sorted(EMOJI_DIR.glob("*.gif"))
    emoji_map: dict[str, dict] = {}
    uploaded = 0
    reused = 0

    for gif_path in gif_files:
        name = gif_path.stem
        if name in existing and not force:
            item = existing[name]
            emoji_map[name] = {"id": str(item["id"]), "animated": bool(item.get("animated", True))}
            reused += 1
            print(f"  ♻️  Giữ nguyên :{name}: (ID: {item['id']})")
            continue

        if name in existing and force:
            old_id = existing[name]["id"]
            _api_request("DELETE", f"/applications/{app_id}/emojis/{old_id}", token)
            time.sleep(0.5)

        b64 = base64.b64encode(gif_path.read_bytes()).decode("ascii")
        data_uri = f"data:image/gif;base64,{b64}"
        created = _api_request(
            "POST",
            f"/applications/{app_id}/emojis",
            token,
            payload={"name": name, "image": data_uri},
        )
        emoji_map[name] = {
            "id": str(created["id"]),
            "animated": bool(created.get("animated", True)),
        }
        uploaded += 1
        print(f"  ✅ Upload :{name}: (ID: {created['id']}, {gif_path.stat().st_size / 1024:.1f} KB)")
        time.sleep(0.6)

    MAP_FILE.parent.mkdir(parents=True, exist_ok=True)
    MAP_FILE.write_text(
        json.dumps(
            {
                "application_id": app_id,
                "emojis": emoji_map,
            },
            indent=2,
            ensure_ascii=False,
        ) + "\n",
        encoding="utf-8",
    )
    print(f"\n🎉 Hoàn tất! Upload mới: {uploaded} | Giữ nguyên: {reused} | Tổng map: {len(emoji_map)}")
    print(f"📄 Đã lưu bản đồ emoji tại: {MAP_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
