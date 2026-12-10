"""Regression tests for /alo TTS bug fixes and multi-voice options (default Vietnamese)."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cogs.alo_tts as alo_tts


def test_default_voice_is_vietnamese_and_ffmpeg_filters_build_cleanly():
    assert alo_tts.DEFAULT_VOICE_ID == "vi_nu"
    vi_default = alo_tts.get_voice_spec(None)
    assert vi_default["lang"] == "vi"
    assert alo_tts.build_ffmpeg_options("vi_nu") == "-t 60"

    male_opts = alo_tts.build_ffmpeg_options("vi_nam")
    assert "-af" in male_opts and "asetrate=" in male_opts
    assert alo_tts.get_voice_spec("en_uk")["tld"] == "co.uk"


def test_alo_syncs_missing_voice_session_and_auto_joins_when_disconnected(monkeypatch):
    async def run():
        bot = mock.Mock()
        cog = alo_tts.AloTtsCog(bot)

        def discard_task(coro):
            coro.close()
            t = mock.Mock()
            t.done.return_value = False
            return t

        bot.loop.create_task = mock.Mock(side_effect=discard_task)

        voice = mock.Mock(id=303, name="CTA Voice")
        voice.connect = mock.AsyncMock()
        guild = mock.Mock(id=1, voice_client=None)
        guild.get_member.return_value = SimpleNamespace(display_name="Nam")
        guild.get_channel.return_value = SimpleNamespace(name="general")

        interaction = mock.Mock()
        interaction.guild = guild
        interaction.user = SimpleNamespace(id=55, display_name="Tester")
        interaction.response = SimpleNamespace(defer=mock.AsyncMock(), send_message=mock.AsyncMock())
        interaction.followup = SimpleNamespace(send=mock.AsyncMock())
        interaction.edit_original_response = mock.AsyncMock()

        monkeypatch.setattr(alo_tts, "load_tts_config", mock.AsyncMock(return_value={"read_name": {"1": False}, "rejoin": {}}))
        monkeypatch.setattr(alo_tts, "load_voice_prefs", mock.AsyncMock(return_value={"guild_default": {}, "user_voice": {}}))

        choice = SimpleNamespace(value="vi_nam", name="🇻🇳 Tiếng Việt — Nam (Trầm ấm)")
        await alo_tts.AloTtsCog.alo_cmd.callback(
            cog, interaction, voice, "Xin chào <@55> <a:obj_core_gold:12345>", choice
        )

        # Tự động connect khi bot chưa ở voice nào và đồng bộ voice_sessions
        voice.connect.assert_awaited_once()
        assert cog.voice_sessions[1]["channel_id"] == 303

        # Hàng đợi nhận văn bản đã làm sạch + đúng giọng vi_nam
        channel_id, queued_text, queued_voice = cog.tts_queues[1].get_nowait()
        assert channel_id == 303
        assert queued_text == "Xin chào Nam obj_core_gold"
        assert queued_voice == "vi_nam"
        interaction.edit_original_response.assert_awaited_once()

    asyncio.run(run())


def test_tts_worker_recovers_missing_session_and_decodes_pcm(tmp_path, monkeypatch):
    async def run():
        audio_path = tmp_path / "voice.mp3"
        audio_path.write_bytes(b"synthetic mp3")

        captured = {}
        vc = mock.Mock()
        vc.is_connected.return_value = True
        vc.is_playing.return_value = False
        vc.channel = SimpleNamespace(id=404)
        vc._connection = SimpleNamespace(dave_protocol_version=1, can_encrypt=True)
        vc.mode = "aead_xchacha20_poly1305_rtpsize"

        def fake_play(source, *, after):
            captured["played"] = True
            captured["is_tracked_pcm"] = isinstance(source, alo_tts._TrackedPCMAudio)
            # Đọc toàn bộ khung từ source giống AudioPlayer
            while source.read():
                pass
            captured["frames_read"] = source.frames_read
            after(None)

        vc.play.side_effect = fake_play

        loop = asyncio.get_running_loop()
        bot = SimpleNamespace(
            loop=loop,
            get_guild=lambda gid: SimpleNamespace(voice_client=vc),
        )
        cog = alo_tts.AloTtsCog(bot)
        # Cố tình để trống voice_sessions[1] để xác nhận worker tự đồng bộ thay vì bỏ qua âm thầm!
        cog.tts_queues[1] = asyncio.Queue()
        cog.tts_queues[1].put_nowait((404, "Alo thử giọng nam", "vi_nam"))

        monkeypatch.setattr(alo_tts, "generate_tts_file", lambda text: str(audio_path))

        def fake_decode(path, voice_id=None):
            captured["voice_id"] = voice_id
            return b"\x01" * (alo_tts.PCM_FRAME_BYTES * 3)

        monkeypatch.setattr(alo_tts, "decode_mp3_to_pcm", fake_decode)

        await cog._tts_worker(1)
        assert captured.get("played") is True
        assert captured.get("is_tracked_pcm") is True
        assert captured.get("voice_id") == "vi_nam"
        assert captured.get("frames_read") == 3
        assert cog.voice_sessions[1]["channel_id"] == 404
        assert not audio_path.exists()

    asyncio.run(run())


def test_decode_mp3_to_pcm_falls_back_when_filter_fails(monkeypatch):
    calls = []

    def fake_run(cmd, *, capture_output, timeout):
        calls.append(cmd)
        if "-af" in cmd:
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"filter unsupported")
        return SimpleNamespace(returncode=0, stdout=b"\x02" * 5000, stderr=b"")

    monkeypatch.setattr(alo_tts.subprocess, "run", fake_run)
    pcm = alo_tts.decode_mp3_to_pcm("/tmp/test.mp3", "vi_nam")
    assert len(calls) == 2
    assert "-af" in calls[0]
    assert "-af" not in calls[1]
    assert "-blocksize" not in calls[0]
    assert "-blocksize" not in calls[1]
    assert len(pcm) % alo_tts.PCM_FRAME_BYTES == 0
    assert len(pcm) >= 5000 + alo_tts.PCM_FRAME_BYTES * 2


def test_wait_for_voice_ready_waits_for_dave_can_encrypt():
    async def run():
        conn = SimpleNamespace(dave_protocol_version=1, can_encrypt=False)
        vc = SimpleNamespace(_connection=conn)

        async def finish_handshake():
            await asyncio.sleep(0.05)
            conn.can_encrypt = True

        task = asyncio.create_task(finish_handshake())
        await alo_tts._wait_for_voice_ready(vc, timeout=1.0)
        await task
        assert conn.can_encrypt is True

    asyncio.run(run())


def test_alovoice_saves_user_and_server_voice_preferences(monkeypatch):
    async def run():
        stored = {"guild_default": {}, "user_voice": {}}

        async def fake_load():
            return {"guild_default": dict(stored["guild_default"]), "user_voice": dict(stored["user_voice"])}

        async def fake_save(data):
            stored.clear()
            stored.update(data)
            return True

        monkeypatch.setattr(alo_tts, "load_voice_prefs", fake_load)
        monkeypatch.setattr(alo_tts, "save_voice_prefs", fake_save)
        monkeypatch.setattr(alo_tts, "is_officer", lambda u: getattr(u, "officer", False))

        cog = alo_tts.AloTtsCog(mock.Mock())

        # User thường đổi giọng cá nhân -> OK
        inter_user = SimpleNamespace(
            guild=SimpleNamespace(id=1),
            user=SimpleNamespace(id=10, officer=False),
            response=SimpleNamespace(defer=mock.AsyncMock(), send_message=mock.AsyncMock()),
            followup=SimpleNamespace(send=mock.AsyncMock()),
            edit_original_response=mock.AsyncMock(),
        )
        await alo_tts.AloTtsCog.alovoice_cmd.callback(
            cog, inter_user, SimpleNamespace(value="vi_nam", name="Nam"), None
        )
        assert stored["user_voice"]["10"] == "vi_nam"

        # User thường thử đổi giọng toàn server -> bị chặn
        inter_denied = SimpleNamespace(
            guild=SimpleNamespace(id=1),
            user=SimpleNamespace(id=10, officer=False),
            response=SimpleNamespace(defer=mock.AsyncMock(), send_message=mock.AsyncMock()),
            followup=SimpleNamespace(send=mock.AsyncMock()),
            edit_original_response=mock.AsyncMock(),
        )
        await alo_tts.AloTtsCog.alovoice_cmd.callback(
            cog, inter_denied, SimpleNamespace(value="ja", name="Nhật"), SimpleNamespace(value="server")
        )
        inter_denied.response.send_message.assert_awaited_once()
        assert "1" not in stored["guild_default"]

        # Officer đổi giọng mặc định toàn server -> OK
        inter_off = SimpleNamespace(
            guild=SimpleNamespace(id=1),
            user=SimpleNamespace(id=20, officer=True),
            response=SimpleNamespace(defer=mock.AsyncMock(), send_message=mock.AsyncMock()),
            followup=SimpleNamespace(send=mock.AsyncMock()),
            edit_original_response=mock.AsyncMock(),
        )
        await alo_tts.AloTtsCog.alovoice_cmd.callback(
            cog, inter_off, SimpleNamespace(value="vi_nhanh", name="Nhanh"), SimpleNamespace(value="server")
        )
        assert stored["guild_default"]["1"] == "vi_nhanh"

        # Kiểm tra thứ tự ưu tiên: override > user_voice > guild_default > vi_nu
        assert await cog.resolve_voice_id(1, user_id=10, override_voice="en_us") == "en_us"
        assert await cog.resolve_voice_id(1, user_id=10) == "vi_nam"
        assert await cog.resolve_voice_id(1, user_id=99) == "vi_nhanh"
        assert await cog.resolve_voice_id(999, user_id=99) == "vi_nu"

    asyncio.run(run())
