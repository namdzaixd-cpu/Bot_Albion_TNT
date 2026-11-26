"""Consumer-visible regressions for TTS cleanup."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from cogs import alo_tts


def test_tts_generation_failure_removes_partial_file(tmp_path, monkeypatch):
    monkeypatch.setattr(alo_tts, "DATA_DIR", tmp_path)
    monkeypatch.setattr(alo_tts, "gTTS", mock.Mock(side_effect=RuntimeError("generation failed")))
    with pytest.raises(RuntimeError, match="generation failed"):
        alo_tts.generate_tts_file("hello")
    assert list(tmp_path.iterdir()) == []


def test_tts_success_has_finite_provider_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(alo_tts, "DATA_DIR", tmp_path)
    def create_audio(*, text, lang, timeout=None):
        assert timeout is not None and 0 < timeout <= 30
        return SimpleNamespace(save=lambda path: Path(path).write_bytes(b"synthetic audio"))
    monkeypatch.setattr(alo_tts, "gTTS", create_audio)
    path = Path(alo_tts.generate_tts_file("hello"))
    assert path.read_bytes() == b"synthetic audio"
    path.unlink()


def test_tts_playback_failure_cleans_audio(tmp_path, monkeypatch):
    async def exercise():
        path = tmp_path / "voice.mp3"
        path.write_bytes(b"synthetic audio")
        vc = SimpleNamespace(channel=SimpleNamespace(id=10), is_connected=lambda: True,
                             is_playing=lambda: False,
                             play=mock.Mock(side_effect=RuntimeError("playback failed")))
        bot = SimpleNamespace(loop=asyncio.get_running_loop(), get_guild=lambda _: SimpleNamespace(voice_client=vc))
        cog = alo_tts.AloTtsCog(bot)
        cog.voice_sessions[1] = {"channel_id": 10}
        cog.tts_queues[1] = asyncio.Queue()
        cog.tts_queues[1].put_nowait((10, "hello"))
        monkeypatch.setattr(alo_tts, "generate_tts_file", lambda _: str(path))
        monkeypatch.setattr(alo_tts.discord, "FFmpegPCMAudio", lambda *a, **k: SimpleNamespace(cleanup=lambda: None))
        await cog._tts_worker(1)
        assert not path.exists()
    asyncio.run(exercise())


def test_cancelled_tts_generation_cleans_late_executor_result(tmp_path):
    async def exercise():
        loop = asyncio.get_running_loop()
        generated = loop.create_future()
        started = asyncio.Event()
        def run_in_executor(*_):
            started.set()
            return generated
        vc = SimpleNamespace(channel=SimpleNamespace(id=10), is_connected=lambda: True)
        bot = SimpleNamespace(loop=SimpleNamespace(run_in_executor=run_in_executor),
                              get_guild=lambda _: SimpleNamespace(voice_client=vc))
        cog = alo_tts.AloTtsCog(bot)
        cog.voice_sessions[1] = {"channel_id": 10}
        cog.tts_queues[1] = asyncio.Queue()
        cog.tts_queues[1].put_nowait((10, "hello"))
        worker = asyncio.create_task(cog._tts_worker(1))
        await started.wait()
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker
        path = tmp_path / "late.mp3"
        path.write_bytes(b"late audio")
        generated.set_result(str(path))
        await asyncio.sleep(0)
        assert not path.exists()
    asyncio.run(exercise())


def test_tts_real_provider_constructor_supports_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(alo_tts, "DATA_DIR", tmp_path)
    monkeypatch.setattr(alo_tts.gTTS, "save", lambda self, path: Path(path).write_bytes(b"audio"))
    path = Path(alo_tts.generate_tts_file("xin chào"))
    assert path.read_bytes() == b"audio"
    path.unlink()
