import asyncio
import io
import os
import re
import shutil
import subprocess
import tempfile
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands
from gtts import gTTS

from core.config import DATA_DIR, STORAGE_DIR
from core.permissions import is_officer
from core.db import async_execute
from core.storage import load_json_async, save_json_async

# ==============================================================================
# HỆ THỐNG TTS VOICE "ALO" (Bot join voice, đọc chat bằng giọng Google TTS + FFmpeg)
# ==============================================================================

MENTION_RE = re.compile(r"<@!?(\d+)>")
CHANNEL_MENTION_RE = re.compile(r"<#(\d+)>")
CUSTOM_EMOJI_RE = re.compile(r"<a?:(\w+):\d+>")
URL_RE = re.compile(r"https?://\S+")

VOICE_PREFS_FILE = os.path.join(STORAGE_DIR, "tnc_alo_voices_v1.json")
MAX_TTS_CHARS = 400
PLAYBACK_TIMEOUT_SECONDS = 70.0
DEFAULT_VOICE_ID = "vi_nu"

# Danh sách giọng đọc (mặc định Tiếng Việt, dùng gTTS + bộ lọc FFmpeg → 100% ổn định trên Render)
TTS_VOICES: dict[str, dict] = {
    "vi_nu": {
        "label": "🇻🇳 Tiếng Việt — Nữ (Mặc định)",
        "lang": "vi",
        "tld": "com",
        "af": "",
    },
    "vi_nam": {
        "label": "🇻🇳 Tiếng Việt — Nam (Trầm ấm)",
        "lang": "vi",
        "tld": "com",
        "af": "asetrate=24000*0.84,aresample=48000,atempo=1.18",
    },
    "vi_nhanh": {
        "label": "🇻🇳 Tiếng Việt — Nhanh (Call CTA/ZvZ)",
        "lang": "vi",
        "tld": "com",
        "af": "atempo=1.25",
    },
    "vi_cham": {
        "label": "🇻🇳 Tiếng Việt — Chậm rõ",
        "lang": "vi",
        "tld": "com",
        "af": "atempo=0.88",
    },
    "vi_cao": {
        "label": "🇻🇳 Tiếng Việt — Giọng cao (Vui nhộn)",
        "lang": "vi",
        "tld": "com",
        "af": "asetrate=24000*1.18,aresample=48000,atempo=0.86",
    },
    "en_us": {
        "label": "🇺🇸 Tiếng Anh (US)",
        "lang": "en",
        "tld": "com",
        "af": "",
    },
    "en_uk": {
        "label": "🇬🇧 Tiếng Anh (UK)",
        "lang": "en",
        "tld": "co.uk",
        "af": "",
    },
    "ja": {
        "label": "🇯🇵 Tiếng Nhật",
        "lang": "ja",
        "tld": "com",
        "af": "",
    },
    "ko": {
        "label": "🇰🇷 Tiếng Hàn",
        "lang": "ko",
        "tld": "com",
        "af": "",
    },
    "zh": {
        "label": "🇨🇳 Tiếng Trung",
        "lang": "zh-CN",
        "tld": "com",
        "af": "",
    },
}

VOICE_CHOICES = [
    app_commands.Choice(name=meta["label"], value=key)
    for key, meta in TTS_VOICES.items()
]


def _default_voice_prefs() -> dict:
    return {"guild_default": {}, "user_voice": {}}


def get_voice_spec(voice_id: Optional[str]) -> dict:
    if voice_id and voice_id in TTS_VOICES:
        return TTS_VOICES[voice_id]
    return TTS_VOICES[DEFAULT_VOICE_ID]


def build_ffmpeg_options(voice_id: Optional[str] = None) -> str:
    spec = get_voice_spec(voice_id)
    af = spec.get("af", "").strip()
    if af:
        return f'-t 60 -af "{af}"'
    return "-t 60"


async def load_voice_prefs() -> dict:
    try:
        data = await load_json_async(VOICE_PREFS_FILE, _default_voice_prefs)
        if not isinstance(data, dict):
            return _default_voice_prefs()
        data.setdefault("guild_default", {})
        data.setdefault("user_voice", {})
        return data
    except Exception as error:
        print(f"⚠️ [ALO-TTS] Không đọc được cấu hình giọng đọc, dùng mặc định Tiếng Việt: {error}")
        return _default_voice_prefs()


async def save_voice_prefs(data: dict) -> bool:
    return await save_json_async(data, VOICE_PREFS_FILE)


async def load_tts_config():
    data = {"read_name": {}, "rejoin": {}}
    response, error = await async_execute(
        lambda client: client.table("alo_tts_config").select("*").eq("id", 1)
    )
    if error:
        raise RuntimeError(f"Error loading alo_tts_config: {error}")
    if response and response.data:
        row = response.data[0]
        data["read_name"] = row.get("read_name", {})
        data["rejoin"] = row.get("rejoin", {})
    return data


async def save_tts_config(data):
    record = {
        "id": 1,
        "read_name": data.get("read_name", {}),
        "rejoin": data.get("rejoin", {}),
    }
    _, error = await async_execute(
        lambda client: client.table("alo_tts_config").upsert(record)
    )
    if error:
        raise RuntimeError(f"Error saving alo_tts_config: {error}")


def clean_raw_text_for_tts(text: str, guild: Optional[discord.Guild] = None) -> str:
    """Làm sạch văn bản thô trước khi đưa qua TTS (mention, link, emoji custom, giới hạn độ dài)."""
    cleaned = text or ""
    cleaned = URL_RE.sub("đường link", cleaned)

    def repl_mention(m):
        uid = int(m.group(1))
        member = guild.get_member(uid) if guild else None
        return member.display_name if member else "ai đó"

    def repl_channel(m):
        ch = guild.get_channel(int(m.group(1))) if guild else None
        return f"kênh {ch.name}" if ch else "một kênh"

    cleaned = MENTION_RE.sub(repl_mention, cleaned)
    cleaned = CHANNEL_MENTION_RE.sub(repl_channel, cleaned)
    cleaned = CUSTOM_EMOJI_RE.sub(lambda m: m.group(1), cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > MAX_TTS_CHARS:
        cleaned = cleaned[:MAX_TTS_CHARS].rstrip()
    return cleaned


def clean_text_for_tts(message: discord.Message) -> str:
    """Làm sạch nội dung tin nhắn trước khi đưa qua TTS (mention, link, emoji custom...)."""
    return clean_raw_text_for_tts(message.content or "", message.guild)


def _remove_tts_file(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError as error:
        print(f"❌ [ALO-TTS] Không xóa được audio tạm: {error}")


PCM_FRAME_BYTES = 3840  # 20ms @ 48kHz, stereo, s16le (chuẩn Discord OpusEncoder.FRAME_SIZE)


def decode_mp3_to_pcm(path: str, voice_id: Optional[str] = None) -> bytes:
    """Giải mã MP3 sang PCM 48kHz stereo chuẩn Discord bằng FFmpeg (không dùng -blocksize).

    Nếu bộ lọc âm thanh (-af) gặp lỗi trên một bản FFmpeg cụ thể, tự động fallback
    về giải mã gốc không filter để bot luôn phát tiếng thành công.
    """
    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    spec = get_voice_spec(voice_id)
    af = spec.get("af", "").strip()

    def _run(filter_str: str) -> subprocess.CompletedProcess:
        cmd = [ffmpeg_bin, "-v", "error", "-i", path]
        if filter_str:
            cmd.extend(["-af", filter_str])
        cmd.extend(["-f", "s16le", "-ar", "48000", "-ac", "2", "-t", "60", "pipe:1"])
        return subprocess.run(cmd, capture_output=True, timeout=20)

    res = _run(af)
    if af and (res.returncode != 0 or not res.stdout):
        err_txt = res.stderr.decode(errors="replace").strip()
        print(f"⚠️ [ALO-TTS] Bộ lọc giọng '{voice_id}' lỗi ({err_txt or f'rc={res.returncode}'}) — fallback giọng gốc.")
        res = _run("")

    if res.returncode != 0 or not res.stdout:
        err_txt = res.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"FFmpeg decode lỗi (rc={res.returncode}): {err_txt or '0 bytes PCM'}")

    pcm = res.stdout
    rem = len(pcm) % PCM_FRAME_BYTES
    pad = (PCM_FRAME_BYTES - rem) if rem else 0
    # Đệm thêm 2 khung im lặng (40ms) cuối câu để chữ cuối không bị cắt cụt
    return pcm + bytes(pad + PCM_FRAME_BYTES * 2)


class _TrackedPCMAudio(discord.PCMAudio):
    """PCMAudio đếm số khung 20ms đã đọc để ghi log chẩn đoán phát thực tế."""

    def __init__(self, pcm_bytes: bytes):
        super().__init__(io.BytesIO(pcm_bytes))
        self.frames_read = 0

    def read(self) -> bytes:
        chunk = super().read()
        if chunk:
            self.frames_read += 1
        return chunk


def _get_voice_diag(vc) -> dict:
    conn = getattr(vc, "_connection", None)
    dave_ver = getattr(conn, "dave_protocol_version", None) if conn is not None else None
    can_enc = getattr(conn, "can_encrypt", None) if conn is not None else None
    dave_sess = getattr(conn, "dave_session", None) if conn is not None else None
    dave_epoch = getattr(dave_sess, "epoch", None) if dave_sess is not None else None
    dave_ready = getattr(dave_sess, "ready", None) if dave_sess is not None else None
    mode = getattr(vc, "mode", None)
    return {
        "dave_ver": dave_ver,
        "dave_epoch": dave_epoch,
        "dave_ready": dave_ready,
        "can_encrypt": can_enc,
        "mode": mode,
        "opus_loaded": discord.opus.is_loaded(),
    }


async def _wait_for_voice_ready(vc, timeout: float = 3.0) -> None:
    """Chờ ngắn để bắt tay DAVE E2EE (can_encrypt=True) hoàn tất trước khi đẩy gói âm thanh."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        conn = getattr(vc, "_connection", None)
        if conn is None:
            return
        dave_ver = getattr(conn, "dave_protocol_version", 0)
        can_enc = getattr(conn, "can_encrypt", False)
        if not isinstance(dave_ver, int) or dave_ver == 0 or can_enc:
            return
        await asyncio.sleep(0.1)


def _run_voice_env_self_check() -> str:
    """Kiểm tra nhanh môi trường Voice/TTS lúc khởi động (chạy 1 lần trong worker thread)."""
    parts = []
    # 1. Kiểm tra davey & PyNaCl
    try:
        import davey
        parts.append(f"davey={getattr(davey, '__version__', '?')}")
    except Exception as exc:
        parts.append(f"davey=MISSING({exc})")
    try:
        import nacl
        parts.append(f"PyNaCl={getattr(nacl, '__version__', '?')}")
    except Exception as exc:
        parts.append(f"PyNaCl=MISSING({exc})")

    # 2. Kiểm tra libopus
    if not discord.opus.is_loaded():
        try:
            discord.opus._load_default()
        except Exception:
            pass
    parts.append(f"opus={discord.opus.is_loaded()}")

    # 3. Kiểm tra phiên bản FFmpeg + decode thử
    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    try:
        ver = subprocess.run([ffmpeg_bin, "-version"], capture_output=True, text=True, timeout=5)
        first_line = (ver.stdout.splitlines()[0] if ver.stdout else "unknown")[:60]
        parts.append(f"ffmpeg='{first_line}'")
    except Exception as exc:
        parts.append(f"ffmpeg=ERR({exc})")

    # 4. Thử sinh & giải mã 1 từ tiếng Việt ngắn
    tmp_path = None
    try:
        tmp_path = generate_tts_file("Alo")
        mp3_sz = os.path.getsize(tmp_path)
        pcm = decode_mp3_to_pcm(tmp_path, "vi_nhanh")
        parts.append(f"selftest=OK(mp3={mp3_sz}B,pcm={len(pcm)}B)")
    except Exception as exc:
        parts.append(f"selftest=FAIL({exc})")
    finally:
        if tmp_path:
            _remove_tts_file(tmp_path)

    return " | ".join(parts)


def generate_tts_file(text: str, lang: str = "vi", tld: str = "com") -> str:
    fd, path = tempfile.mkstemp(suffix=".mp3", dir=DATA_DIR)
    os.close(fd)
    try:
        kwargs = {"text": text, "lang": lang, "timeout": 15}
        if tld and tld != "com":
            kwargs["tld"] = tld
        tts = gTTS(**kwargs)
        tts.save(path)
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            raise RuntimeError("File audio TTS sinh ra bị rỗng")
    except Exception:
        _remove_tts_file(path)
        raise
    return path


class AloTtsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._config_lock = asyncio.Lock()
        self._voice_prefs_lock = asyncio.Lock()
        # voice_sessions[guild_id] = {"channel_id": int, "intentional_leave": bool}
        self.voice_sessions = {}
        # mute_state[guild_id] = True/False (tạm tắt tiếng đọc, bot vẫn ở lại voice)
        self.mute_state = {}
        # tts_queues[guild_id] = asyncio.Queue chứa (source_channel_id, text[, voice_id])
        self.tts_queues = {}
        # tts_workers[guild_id] = asyncio.Task đang xử lý queue
        self.tts_workers = {}
        # cờ đánh dấu đã chạy tự động vào lại voice sau khi khởi động (tránh reconnect storm khi gateway resume)
        self._startup_reconnect_done = False

    async def cog_unload(self):
        workers = list(self.tts_workers.values())
        for worker in workers:
            worker.cancel()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)

    async def resolve_voice_id(
        self,
        guild_id: int,
        user_id: Optional[int] = None,
        override_voice: Optional[str] = None,
    ) -> str:
        if override_voice and override_voice in TTS_VOICES:
            return override_voice
        prefs = await load_voice_prefs()
        if user_id is not None:
            user_choice = prefs.get("user_voice", {}).get(str(user_id))
            if user_choice in TTS_VOICES:
                return user_choice
        guild_choice = prefs.get("guild_default", {}).get(str(guild_id))
        if guild_choice in TTS_VOICES:
            return guild_choice
        return DEFAULT_VOICE_ID

    async def enqueue_tts(
        self,
        guild: discord.Guild,
        text: str,
        author_name: str,
        source_channel_id: int,
        *,
        user_id: Optional[int] = None,
        voice_id: Optional[str] = None,
    ):
        cleaned = clean_raw_text_for_tts(text, guild)
        if not cleaned:
            return
        guild_id = guild.id
        config = await load_tts_config()
        read_name = config.get("read_name", {}).get(str(guild_id), True)
        full_text = f"{author_name} nói: {cleaned}" if read_name else cleaned
        chosen_voice = await self.resolve_voice_id(guild_id, user_id=user_id, override_voice=voice_id)

        if guild_id not in self.tts_queues:
            self.tts_queues[guild_id] = asyncio.Queue()
        await self.tts_queues[guild_id].put((source_channel_id, full_text, chosen_voice))

        if guild_id not in self.tts_workers or self.tts_workers[guild_id].done():
            self.tts_workers[guild_id] = self.bot.loop.create_task(self._tts_worker(guild_id))

    async def _tts_worker(self, guild_id):
        queue = self.tts_queues[guild_id]
        while not queue.empty():
            item = await queue.get()
            if len(item) == 2:
                source_channel_id, text = item
                voice_id = DEFAULT_VOICE_ID
            else:
                source_channel_id, text, voice_id = item

            if self.mute_state.get(guild_id):
                continue

            guild = self.bot.get_guild(guild_id)
            vc = guild.voice_client if guild else None
            if not vc or not vc.is_connected() or not getattr(vc, "channel", None) or vc.channel.id != source_channel_id:
                print(f"⚠️ [ALO-TTS] Bỏ qua đọc: bot không còn kết nối đúng voice {source_channel_id}.")
                continue

            session = self.voice_sessions.get(guild_id)
            if not session:
                # Tự đồng bộ nếu voice_client đang kết nối thật nhưng session chưa kịp khởi tạo
                session = {"channel_id": vc.channel.id, "intentional_leave": False}
                self.voice_sessions[guild_id] = session
            if source_channel_id != session.get("channel_id"):
                continue

            spec = get_voice_spec(voice_id)
            lang = spec["lang"]
            tld = spec["tld"]
            if lang == "vi" and tld == "com":
                exec_coro = self.bot.loop.run_in_executor(None, generate_tts_file, text)
            else:
                exec_coro = self.bot.loop.run_in_executor(None, generate_tts_file, text, lang, tld)

            generated = asyncio.ensure_future(exec_coro)
            try:
                path = await asyncio.shield(generated)
            except asyncio.CancelledError:
                # Executor work cannot be cancelled; clean its result when it finishes.
                def clean_generated(future):
                    if not future.cancelled() and future.exception() is None:
                        _remove_tts_file(future.result())
                generated.add_done_callback(clean_generated)
                raise
            except Exception as error:
                print(f"❌ [ALO-TTS] Lỗi tạo audio ({voice_id}): {error}")
                continue

            finished = asyncio.Event()
            source = None
            playing = False
            started_play_at = 0.0
            play_err = [None]

            def after_play(error, path=path):
                play_err[0] = error
                if error:
                    print(f"❌ [ALO-TTS] Lỗi trong luồng phát audio: {error}")
                _remove_tts_file(path)
                try:
                    self.bot.loop.call_soon_threadsafe(finished.set)
                except RuntimeError:
                    pass

            try:
                wait_busy = 0.0
                while vc.is_playing() and wait_busy < PLAYBACK_TIMEOUT_SECONDS:
                    await asyncio.sleep(0.3)
                    wait_busy += 0.3
                if vc.is_playing():
                    print("⚠️ [ALO-TTS] Audio trước bị kẹt quá lâu — dừng để phát câu mới.")
                    vc.stop()

                current_session = self.voice_sessions.get(guild_id)
                if (
                    self.mute_state.get(guild_id)
                    or not current_session
                    or current_session.get("channel_id") != source_channel_id
                    or not vc.is_connected()
                    or not getattr(vc, "channel", None)
                    or vc.channel.id != source_channel_id
                ):
                    continue

                # Đảm bảo DAVE E2EE đã sẵn sàng trước khi gửi khung âm thanh đầu tiên
                await _wait_for_voice_ready(vc, timeout=3.0)

                # Giải mã MP3 -> PCM 48kHz stereo chuẩn Discord bằng FFmpeg (không dùng -blocksize)
                pcm_bytes = await self.bot.loop.run_in_executor(None, decode_mp3_to_pcm, path, voice_id)
                _remove_tts_file(path)

                diag = _get_voice_diag(vc)
                dur_s = len(pcm_bytes) / (PCM_FRAME_BYTES * 50.0)
                print(
                    f"🔊 [ALO-TTS] Phát voice={voice_id} | pcm={len(pcm_bytes)}B ({dur_s:.1f}s) | "
                    f"dave=v{diag['dave_ver']}/ep={diag['dave_epoch']}/enc={diag['can_encrypt']} | "
                    f"opus={diag['opus_loaded']} | mode={diag['mode']}"
                )

                source = _TrackedPCMAudio(pcm_bytes)
                started_play_at = time.monotonic()
                vc.play(source, after=after_play)
                playing = True
                try:
                    await asyncio.wait_for(finished.wait(), timeout=PLAYBACK_TIMEOUT_SECONDS)
                except asyncio.TimeoutError:
                    print("⚠️ [ALO-TTS] Phát audio quá hạn 70s — tự dừng tránh treo hàng đợi.")
                    if vc.is_playing():
                        vc.stop()
                else:
                    elapsed = time.monotonic() - started_play_at
                    print(
                        f"✅ [ALO-TTS] Phát xong voice={voice_id} | frames={source.frames_read} "
                        f"({source.frames_read * 0.02:.2f}s) | elapsed={elapsed:.2f}s | err={play_err[0]}"
                    )
            except asyncio.CancelledError:
                if playing:
                    vc.stop()
                raise
            except Exception as error:
                print(f"❌ [ALO-TTS] Lỗi phát audio: {error}")
            finally:
                try:
                    if source is not None:
                        source.cleanup()
                finally:
                    _remove_tts_file(path)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        if message.guild and isinstance(message.channel, discord.VoiceChannel) and not message.content.startswith(("!", ".")):
            vc = message.guild.voice_client
            session = self.voice_sessions.get(message.guild.id)
            if not session and vc and vc.is_connected() and vc.channel and vc.channel.id == message.channel.id:
                session = {"channel_id": message.channel.id, "intentional_leave": False}
                self.voice_sessions[message.guild.id] = session
            if session and session.get("channel_id") == message.channel.id:
                text = clean_text_for_tts(message)
                if text:
                    try:
                        await self.enqueue_tts(
                            message.guild,
                            text,
                            message.author.display_name,
                            message.channel.id,
                            user_id=message.author.id,
                        )
                    except Exception as error:
                        print(f"❌ [ALO-TTS] Không thể đọc cấu hình TTS: {error}")

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """Track bot moves and reconnect after unexpected disconnects."""
        if member.id != self.bot.user.id:
            return
        guild = member.guild

        if before.channel is not None and after.channel is not None:
            session = self.voice_sessions.get(guild.id)
            if session and before.channel.id != after.channel.id:
                session["channel_id"] = after.channel.id
                voice_client = guild.voice_client
                if voice_client and voice_client.is_playing():
                    voice_client.stop()
            return

        if before.channel is not None and after.channel is None:
            session = self.voice_sessions.get(guild.id)
            if session and session.get("intentional_leave"):
                self.voice_sessions.pop(guild.id, None)
                self.mute_state.pop(guild.id, None)
                return

            channel_id = before.channel.id
            try:
                config = await load_tts_config()
            except Exception as error:
                print(f"Error loading alo_tts_config for reconnect: {error}")
                return
            if config.get("rejoin", {}).get(str(channel_id)):
                await asyncio.sleep(3)
                channel = guild.get_channel(channel_id)
                if channel:
                    try:
                        await channel.connect()
                        self.voice_sessions[guild.id] = {"channel_id": channel.id, "intentional_leave": False}
                        print(f"🔄 [ALO] Đã tự rejoin lại {channel.name}")
                    except Exception as error:
                        print(f"⚠️ [ALO] Rejoin thất bại: {error}")
                        self.voice_sessions.pop(guild.id, None)
                else:
                    self.voice_sessions.pop(guild.id, None)
            else:
                self.voice_sessions.pop(guild.id, None)
                self.mute_state.pop(guild.id, None)

    @commands.Cog.listener()
    async def on_ready(self):
        """Khi bot khởi động (sau mỗi lần Render redeploy / restart), tự động vào
        lại các voice channel đã bật cấu hình rejoin — chống bot bị văng khỏi voice
        mỗi lần push code lên."""
        if self._startup_reconnect_done:
            return
        self._startup_reconnect_done = True
        # Chạy nền, delay để guild/channel cache load xong trước khi connect
        self.bot.loop.create_task(self._restore_voice_on_startup())
        self.bot.loop.create_task(self._log_voice_env_once())

    async def _log_voice_env_once(self):
        try:
            summary = await asyncio.to_thread(_run_voice_env_self_check)
            print(f"🔍 [ALO-TTS Env] {summary}")
        except Exception as exc:
            print(f"⚠️ [ALO-TTS Env] Tự kiểm tra thất bại: {exc}")

    async def _restore_voice_on_startup(self, retries: int = 6, delay: int = 8):
        await asyncio.sleep(delay)  # chờ gateway + cache kênh ổn định
        try:
            config = await load_tts_config()
        except Exception as error:
            print(f"Error loading alo_tts_config for startup reconnect: {error}")
            return
        rejoin_cfg = config.get("rejoin", {})
        for channel_id_str, enabled in rejoin_cfg.items():
            if not enabled:
                continue
            channel_id = int(channel_id_str)
            for attempt in range(1, retries + 1):
                try:
                    channel = self.bot.get_channel(channel_id)
                    if not channel:
                        # channel chưa nằm trong cache, chờ thêm rồi thử lại
                        await asyncio.sleep(3)
                        continue
                    guild = channel.guild
                    vc = guild.voice_client
                    if vc and vc.is_connected():
                        if vc.channel.id != channel.id:
                            await vc.move_to(channel)
                    else:
                        await channel.connect()
                    self.voice_sessions[guild.id] = {"channel_id": channel.id, "intentional_leave": False}
                    self.mute_state[guild.id] = False
                    print(f"🔄 [ALO] Đã tự vào lại voice {channel.name} sau khi khởi động")
                    break
                except Exception as e:
                    print(f"⚠️ [ALO] Startup reconnect thất bại (lần {attempt}/{retries}): {e}")
                    await asyncio.sleep(5)

    @app_commands.command(name="alojoin", description="Bot join (hoặc kéo qua) voice channel bạn đang đứng")
    async def alojoin_cmd(self, interaction: discord.Interaction):
        guild = interaction.guild
        
        if not interaction.user.voice or not interaction.user.voice.channel:
            return await interaction.response.send_message("❌ Bạn phải đang ở trong 1 voice channel!", ephemeral=True)
        channel = interaction.user.voice.channel
        vc = guild.voice_client

        if vc and vc.channel.id == channel.id:
            self.voice_sessions[guild.id] = {"channel_id": channel.id, "intentional_leave": False}
            return await interaction.response.send_message(f"✅ Bot đã ở **{channel.name}** rồi!", ephemeral=True)

        await interaction.response.defer(ephemeral=True)
        try:
            if vc:
                await vc.move_to(channel)
            else:
                await channel.connect()
            self.voice_sessions[guild.id] = {"channel_id": channel.id, "intentional_leave": False}
            self.mute_state[guild.id] = False
            await interaction.followup.send(f"✅ Bot đã vào **{channel.name}**! Cứ nhắn chat trong voice là bot đọc.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Không thể join voice: {e}", ephemeral=True)

    @app_commands.command(name="aloleave", description="Bot rời voice hiện tại")
    async def aloleave_cmd(self, interaction: discord.Interaction):
        guild = interaction.guild
        
        vc = guild.voice_client
        if not vc:
            return await interaction.response.send_message("❌ Bot không ở voice nào cả!", ephemeral=True)

        session = self.voice_sessions.get(guild.id, {})
        session["intentional_leave"] = True
        self.voice_sessions[guild.id] = session

        channel_name = vc.channel.name
        await interaction.response.defer(ephemeral=True)
        try:
            await vc.disconnect()
        except Exception as error:
            session["intentional_leave"] = False
            return await interaction.followup.send(f"❌ Không thể rời voice: {error}", ephemeral=True)
        self.voice_sessions.pop(guild.id, None)
        self.mute_state.pop(guild.id, None)
        await interaction.followup.send(f"👋 Bot đã rời **{channel_name}**.", ephemeral=True)

    @app_commands.command(name="alonametoggle", description="Bật/tắt đọc tên người gửi trước nội dung (áp dụng toàn server)")
    async def alonametoggle_cmd(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            async with self._config_lock:
                config = await load_tts_config()
                read_name = config.setdefault("read_name", {})
                guild_id = str(interaction.guild.id)
                read_name[guild_id] = not read_name.get(guild_id, True)
                await save_tts_config(config)
        except Exception as error:
            return await interaction.followup.send(f"❌ Không thể cập nhật cấu hình: `{error}`", ephemeral=True)
        state = "BẬT ✅" if read_name[guild_id] else "TẮT ❌"
        await interaction.edit_original_response(
            content=f"🔊 Đọc tên người gửi: **{state}** (áp dụng cho toàn bộ server)"
        )

    @app_commands.command(name="alo", description="Đọc văn bản bằng giọng nói vào voice channel (mặc định Tiếng Việt)")
    @app_commands.describe(
        voice="Voice channel muốn bot đọc (nếu bot chưa vào voice nào sẽ tự động join)",
        noi_dung="Nội dung muốn bot đọc",
        giong="Tùy chọn đổi giọng đọc cho câu này (mặc định dùng giọng đã chọn / Tiếng Việt)",
    )
    @app_commands.choices(giong=VOICE_CHOICES)
    async def alo_cmd(
        self,
        interaction: discord.Interaction,
        voice: discord.VoiceChannel,
        noi_dung: str,
        giong: Optional[app_commands.Choice[str]] = None,
    ):
        guild = interaction.guild
        if self.mute_state.get(guild.id):
            return await interaction.response.send_message(
                "🔇 Bot đang bị mute ở voice này, dùng `/alounmute` trước.", ephemeral=True
            )

        cleaned = clean_raw_text_for_tts(noi_dung, guild)
        if not cleaned:
            return await interaction.response.send_message(
                "❌ Nội dung đọc đang trống hoặc không hợp lệ!", ephemeral=True
            )

        voice_client = guild.voice_client
        is_connected = bool(voice_client and voice_client.is_connected())
        if is_connected and getattr(voice_client, "channel", None) and voice_client.channel.id != voice.id:
            return await interaction.response.send_message(
                f"❌ Bot đang ở voice **{voice_client.channel.name}**! "
                f"Dùng `/alojoin` để kéo bot sang **{voice.name}** hoặc chọn đúng voice đó.",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)

        # Nếu bot chưa vào voice nào hoặc kết nối voice bị rớt → tự động kết nối vào `voice`
        if not is_connected:
            try:
                if voice_client is not None:
                    try:
                        await voice_client.disconnect(force=True)
                    except Exception:
                        pass
                await voice.connect()
            except Exception as error:
                return await interaction.followup.send(
                    f"❌ Không thể kết nối vào voice **{voice.name}**: `{error}`", ephemeral=True
                )

        # Luôn đồng bộ voice_sessions để _tts_worker không bao giờ âm thầm bỏ qua câu đọc
        self.voice_sessions[guild.id] = {"channel_id": voice.id, "intentional_leave": False}

        override_voice = giong.value if giong else None
        try:
            await self.enqueue_tts(
                guild,
                cleaned,
                interaction.user.display_name,
                voice.id,
                user_id=getattr(interaction.user, "id", None),
                voice_id=override_voice,
            )
            used_voice = await self.resolve_voice_id(
                guild.id,
                user_id=getattr(interaction.user, "id", None),
                override_voice=override_voice,
            )
        except Exception as error:
            return await interaction.followup.send(f"❌ Không thể đọc cấu hình TTS: `{error}`", ephemeral=True)

        voice_label = get_voice_spec(used_voice)["label"]
        await interaction.edit_original_response(
            content=f"📢 Đã gửi vào hàng chờ đọc ở **{voice.name}** ({voice_label})!"
        )

    @app_commands.command(name="alovoice", description="Đổi giọng đọc TTS mặc định (cá nhân hoặc toàn server)")
    @app_commands.describe(
        giong="Chọn giọng đọc mong muốn (mặc định Tiếng Việt — Nữ)",
        pham_vi="Áp dụng cho riêng bạn hay mặc định toàn server (Officer)",
    )
    @app_commands.choices(
        giong=VOICE_CHOICES,
        pham_vi=[
            app_commands.Choice(name="Chỉ riêng mình tôi", value="user"),
            app_commands.Choice(name="Mặc định toàn server (Officer)", value="server"),
        ],
    )
    async def alovoice_cmd(
        self,
        interaction: discord.Interaction,
        giong: app_commands.Choice[str],
        pham_vi: Optional[app_commands.Choice[str]] = None,
    ):
        scope = pham_vi.value if pham_vi else "user"
        if scope == "server" and not is_officer(interaction.user):
            return await interaction.response.send_message(
                "❌ Chỉ Officer trở lên mới được đổi giọng mặc định toàn server!", ephemeral=True
            )

        await interaction.response.defer(ephemeral=True)
        try:
            async with self._voice_prefs_lock:
                prefs = await load_voice_prefs()
                if scope == "server":
                    prefs.setdefault("guild_default", {})[str(interaction.guild.id)] = giong.value
                else:
                    prefs.setdefault("user_voice", {})[str(interaction.user.id)] = giong.value
                await save_voice_prefs(prefs)
        except Exception as error:
            return await interaction.followup.send(f"❌ Không thể lưu giọng đọc: `{error}`", ephemeral=True)

        scope_text = "mặc định **toàn server**" if scope == "server" else "riêng **của bạn**"
        await interaction.edit_original_response(
            content=f"🎙️ Đã đổi giọng đọc TTS ({scope_text}) sang: **{giong.name}**"
        )

    @app_commands.command(name="aloconfig", description="Bật/tắt bot tự động ở lại voice (khi rớt mạng hoặc restart) — Officer")
    @app_commands.describe(rejoin="Bật/tắt tự động rejoin", voice="Voice channel cần config (mặc định = voice bot đang ở)")
    @app_commands.choices(rejoin=[
        app_commands.Choice(name="Bật", value="on"),
        app_commands.Choice(name="Tắt", value="off"),
    ])
    async def aloconfig_cmd(self, interaction: discord.Interaction, rejoin: app_commands.Choice[str], voice: discord.VoiceChannel = None):
        if not is_officer(interaction.user):
            return await interaction.response.send_message("❌ Bạn không có quyền!", ephemeral=True)

        target_channel = voice
        if not target_channel:
            voice_client = interaction.guild.voice_client
            if not voice_client:
                return await interaction.response.send_message("❌ Bot chưa ở voice nào, vui lòng chỉ định `voice:`!", ephemeral=True)
            target_channel = voice_client.channel

        await interaction.response.defer(ephemeral=True)
        try:
            async with self._config_lock:
                config = await load_tts_config()
                rejoin_config = config.setdefault("rejoin", {})
                rejoin_config[str(target_channel.id)] = rejoin.value == "on"
                await save_tts_config(config)
        except Exception as error:
            return await interaction.followup.send(f"❌ Không thể cập nhật cấu hình: `{error}`", ephemeral=True)
        state = "BẬT ✅" if rejoin.value == "on" else "TẮT ❌"
        await interaction.edit_original_response(
            content=f"⚙️ Tự động rejoin cho **{target_channel.name}**: **{state}**"
        )


    @app_commands.command(name="alomute", description="Tạm tắt tiếng đọc TTS ở voice hiện tại (bot vẫn ở lại)")
    async def alomute_cmd(self, interaction: discord.Interaction):
        guild = interaction.guild
        if not guild.voice_client:
            return await interaction.response.send_message("❌ Bot không ở voice nào cả!", ephemeral=True)
        self.mute_state[guild.id] = True
        await interaction.response.send_message("🔇 Đã tắt tiếng đọc TTS (bot vẫn ở lại voice).", ephemeral=True)

    @app_commands.command(name="alounmute", description="Bật lại tiếng đọc TTS ở voice hiện tại")
    async def alounmute_cmd(self, interaction: discord.Interaction):
        guild = interaction.guild
        if not guild.voice_client:
            return await interaction.response.send_message("❌ Bot không ở voice nào cả!", ephemeral=True)
        self.mute_state[guild.id] = False
        await interaction.response.send_message("🔊 Đã bật lại tiếng đọc TTS.", ephemeral=True)

    @app_commands.command(name="alodiag", description="Kiểm tra nhanh trạng thái Voice/DAVE/FFmpeg của Alo TTS (Officer)")
    async def alodiag_cmd(self, interaction: discord.Interaction):
        if not is_officer(interaction.user):
            return await interaction.response.send_message("❌ Chỉ Officer mới dùng được lệnh này!", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        env_summary = await asyncio.to_thread(_run_voice_env_self_check)
        vc = interaction.guild.voice_client if interaction.guild else None
        if vc:
            d = _get_voice_diag(vc)
            ch_name = getattr(getattr(vc, "channel", None), "name", "unknown")
            vc_text = (
                f"Channel: **{ch_name}** | connected=`{vc.is_connected()}` | playing=`{vc.is_playing()}`\n"
                f"DAVE: `v{d['dave_ver']}` (epoch=`{d['dave_epoch']}`, ready=`{d['dave_ready']}`, can_encrypt=`{d['can_encrypt']}`) | "
                f"mode=`{d['mode']}` | opus=`{d['opus_loaded']}`"
            )
        else:
            vc_text = "Bot hiện chưa ở phòng voice nào."
        await interaction.edit_original_response(
            content=f"🩺 **ALO-TTS Chẩn đoán:**\n{vc_text}\n```text\n{env_summary}\n```"
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(AloTtsCog(bot))
