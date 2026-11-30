import asyncio
from types import SimpleNamespace
from unittest import mock

import discord

import cogs.sbi_announcements as sbi


def test_default_channels_and_prompt_keeps_english_albion_terms():
    cfg = sbi._default_config()
    assert cfg["enabled"] is True
    assert cfg["channel_ids"] == [712542204002041866, 1576868493675208844]
    assert cfg["ping_role_id"] is None

    prompt = sbi.build_translation_prompt("Black Zone and Mists Patch Notes")
    assert "GIỮ NGUYÊN BẰNG TIẾNG ANH" in prompt
    assert "Black Zone" in prompt
    assert "Mists" in prompt
    assert "Avalonian Roads" in prompt
    assert "Corrupted Dungeons" in prompt
    assert "Patch Notes" in prompt


def test_extract_message_text_includes_content_and_embeds():
    embed = discord.Embed(
        title="Hotfix 3 Released",
        description="Balance changes for Black Zone.",
        url="https://albiononline.com/changelog",
    )
    embed.add_field(name="Mists", value="Adjusted chest spawn rates.")
    msg = SimpleNamespace(content="Server Maintenance complete!", embeds=[embed])

    extracted = sbi.extract_message_text(msg)
    assert "Server Maintenance complete!" in extracted
    assert "**Hotfix 3 Released**" in extracted
    assert "Balance changes for Black Zone." in extracted
    assert "**Mists**\nAdjusted chest spawn rates." in extracted
    assert "https://albiononline.com/changelog" in extracted


def test_parse_gemini_translation_extracts_title_and_truncates():
    raw = "TIÊU ĐỀ: 🇻🇳 [Hotfix] Cân bằng vũ khí và cập nhật Black Zone\n\nNội dung bản dịch chi tiết."
    title, body = sbi.parse_gemini_translation(raw)
    assert title == "🇻🇳 [Hotfix] Cân bằng vũ khí và cập nhật Black Zone"
    assert body == "Nội dung bản dịch chi tiết."

    # Trường hợp không có prefix cờ VN và tiêu đề quá dài
    long_title = "A" * 120
    title2, body2 = sbi.parse_gemini_translation(f"**TIÊU ĐỀ:** {long_title}\nDòng 1\nDòng 2")
    assert title2.startswith("🇻🇳 ")
    assert len(title2) <= sbi.MAX_THREAD_NAME_LEN
    assert body2 == "Dòng 1\nDòng 2"

    # Trường hợp AI không trả dòng TIÊU ĐỀ:
    title3, body3 = sbi.parse_gemini_translation("Bản dịch không có dòng tiêu đề")
    assert title3.startswith("🇻🇳 ")
    assert body3 == "Bản dịch không có dòng tiêu đề"


def test_split_message_long_text_keeps_chunks_under_limit():
    paragraphs = [f"Đoạn số {i}: " + ("Albion Online Black Zone " * 20) for i in range(12)]
    full_text = "\n\n".join(paragraphs)
    assert len(full_text) > 5000

    chunks = sbi.split_message(full_text, limit=1900)
    assert len(chunks) >= 3
    assert all(len(c) <= 1900 for c in chunks)
    # Không mất nội dung nào
    reconstructed = "\n\n".join(chunks)
    for i in range(12):
        assert f"Đoạn số {i}:" in reconstructed


def test_parse_message_reference():
    ch_id, msg_id = sbi.parse_message_reference(
        "https://discord.com/channels/712258265769050164/712542204002041866/999888777"
    )
    assert ch_id == 712542204002041866
    assert msg_id == 999888777

    ch_id2, msg_id2 = sbi.parse_message_reference("999888777")
    assert ch_id2 is None
    assert msg_id2 == 999888777

    assert sbi.parse_message_reference("invalid") == (None, None)


def test_call_gemini_translate_ci_safe_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(sbi, "GEMINI_API_KEY", "")
    result = asyncio.run(sbi.call_gemini_translate("Hello Albion"))
    assert result is None


def test_on_message_auto_translates_crosspost_and_skips_duplicate():
    async def run():
        stored = {
            "enabled": True,
            "channel_ids": [712542204002041866, 1576868493675208844],
            "ping_role_id": 555666,
            "threads": {},
        }

        bot = mock.Mock()
        bot.user = SimpleNamespace(id=111)
        cog = sbi.SBIAnnouncementsCog(bot)

        fake_thread = mock.Mock()
        fake_thread.id = 888999
        fake_thread.mention = "<#888999>"
        fake_thread.send = mock.AsyncMock()

        # Tin nhắn crosspost từ SBI thường có author.bot=True và webhook_id!=None
        msg = mock.Mock()
        msg.id = 123456789
        msg.author = SimpleNamespace(id=222, bot=True)
        msg.webhook_id = 333
        msg.channel = SimpleNamespace(id=712542204002041866)
        msg.content = "Patch Notes: Black Zone Outpost changes."
        msg.embeds = []
        msg.thread = None
        msg.guild = None
        msg.create_thread = mock.AsyncMock(return_value=fake_thread)
        msg.add_reaction = mock.AsyncMock()

        async def fake_load(path, default_factory):
            return dict(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        with (
            mock.patch.object(sbi, "load_json_async", side_effect=fake_load),
            mock.patch.object(sbi, "save_json_async", side_effect=fake_save),
            mock.patch.object(
                sbi,
                "call_gemini_translate",
                new=mock.AsyncMock(
                    return_value="TIÊU ĐỀ: 🇻🇳 [Patch Notes] Thay đổi Black Zone Outpost\n\nChi tiết cập nhật Black Zone."
                ),
            ) as mock_gemini,
        ):
            await cog.on_message(msg)

            assert mock_gemini.await_count == 1
            msg.create_thread.assert_awaited_once_with(
                name="🇻🇳 [Patch Notes] Thay đổi Black Zone Outpost",
                auto_archive_duration=1440,
            )
            fake_thread.send.assert_awaited_once()
            sent_text = fake_thread.send.call_args.args[0]
            assert sent_text.startswith("<@&555666>\n")
            assert "Chi tiết cập nhật Black Zone." in sent_text
            msg.add_reaction.assert_awaited_once_with("🇻🇳")
            assert stored["threads"]["123456789"] == "888999"

            # Gọi lại lần 2 trên cùng message -> phải bỏ qua không dịch trùng
            await cog.on_message(msg)
            assert mock_gemini.await_count == 1

    asyncio.run(run())


def test_force_retranslate_reuses_existing_thread():
    async def run():
        bot = mock.Mock()
        bot.user = SimpleNamespace(id=111)
        cog = sbi.SBIAnnouncementsCog(bot)

        existing_thread = mock.Mock()
        existing_thread.id = 777
        existing_thread.mention = "<#777>"
        existing_thread.send = mock.AsyncMock()

        msg = mock.Mock()
        msg.id = 987654
        msg.content = "Updated Hotfix details."
        msg.embeds = []
        msg.thread = existing_thread
        msg.guild = None
        msg.create_thread = mock.AsyncMock()
        msg.add_reaction = mock.AsyncMock()

        with (
            mock.patch.object(sbi, "load_json_async", new=mock.AsyncMock(return_value=sbi._default_config())),
            mock.patch.object(sbi, "save_json_async", new=mock.AsyncMock()),
            mock.patch.object(
                sbi,
                "call_gemini_translate",
                new=mock.AsyncMock(return_value="TIÊU ĐỀ: 🇻🇳 [Hotfix] Cập nhật\n\nNội dung mới."),
            ),
        ):
            ok, status, thread = await cog._translate_and_post(msg, force=True)
            assert ok is True
            assert thread is existing_thread
            msg.create_thread.assert_not_awaited()
            existing_thread.send.assert_awaited_once()
            assert "Bản dịch mới" in existing_thread.send.call_args.args[0]

    asyncio.run(run())


def test_sbi_config_command_requires_officer_and_updates_channels():
    async def run():
        stored = sbi._default_config()
        bot = mock.Mock()
        cog = sbi.SBIAnnouncementsCog(bot)

        # Non-officer bị chặn
        inter_denied = mock.Mock()
        inter_denied.user = SimpleNamespace(id=1)
        inter_denied.response = mock.Mock(send_message=mock.AsyncMock())
        with mock.patch.object(sbi, "is_officer", return_value=False):
            await cog.sbi_config_cmd.callback(cog, inter_denied)
        inter_denied.response.send_message.assert_awaited_once()
        assert "Officer" in inter_denied.response.send_message.call_args.args[0]

        # Officer thêm kênh mới + set ping_role
        inter_ok = mock.Mock()
        inter_ok.user = SimpleNamespace(id=2)
        inter_ok.response = mock.Mock(defer=mock.AsyncMock())
        inter_ok.edit_original_response = mock.AsyncMock()

        new_ch = SimpleNamespace(id=333444555, mention="<#333444555>")
        role = SimpleNamespace(id=999000, mention="<@&999000>")

        async def fake_load(path, default_factory):
            return dict(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        with (
            mock.patch.object(sbi, "is_officer", return_value=True),
            mock.patch.object(sbi, "load_json_async", side_effect=fake_load),
            mock.patch.object(sbi, "save_json_async", side_effect=fake_save),
        ):
            await cog.sbi_config_cmd.callback(
                cog,
                inter_ok,
                action=discord.app_commands.Choice(name="Thêm kênh", value="add"),
                channel=new_ch,
                ping_role=role,
            )

        assert 333444555 in stored["channel_ids"]
        assert stored["ping_role_id"] == 999000
        inter_ok.edit_original_response.assert_awaited_once()

    asyncio.run(run())


def test_mask_key():
    assert sbi.mask_key(None) == "None"
    assert sbi.mask_key("") == "None"
    assert sbi.mask_key("short") == "******"
    assert sbi.mask_key("FAKE_KEY_FOR_TESTING_1234567890") == "`FAKE_KE...7890`"


def test_sbi_config_sets_and_clears_gemini_key():
    async def run():
        stored = sbi._default_config()
        bot = mock.Mock()
        cog = sbi.SBIAnnouncementsCog(bot)

        inter = mock.Mock()
        inter.user = SimpleNamespace(id=2)
        inter.response = mock.Mock(defer=mock.AsyncMock())
        inter.edit_original_response = mock.AsyncMock()

        async def fake_load(path, default_factory):
            return dict(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        with (
            mock.patch.object(sbi, "is_officer", return_value=True),
            mock.patch.object(sbi, "load_json_async", side_effect=fake_load),
            mock.patch.object(sbi, "save_json_async", side_effect=fake_save),
        ):
            # 1. Đặt key mới
            await cog.sbi_config_cmd.callback(
                cog, inter, gemini_key="FAKE_KEY_FOR_TESTING_1234567890"
            )
            assert stored["gemini_api_key"] == "FAKE_KEY_FOR_TESTING_1234567890"
            msg = inter.edit_original_response.call_args.kwargs["content"]
            assert "Đã lưu Gemini API Key mới" in msg
            assert "FAKE_KE" in msg

            # 2. Xóa key
            await cog.sbi_config_cmd.callback(cog, inter, clear_gemini_key=True)
            assert stored["gemini_api_key"] is None
            msg_clear = inter.edit_original_response.call_args.kwargs["content"]
            assert "Đã xóa Gemini API Key" in msg_clear

    asyncio.run(run())


def test_call_gemini_translate_uses_database_key_when_env_empty(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(sbi, "GEMINI_API_KEY", "")

    async def run():
        cfg = {"gemini_api_key": "AQ.TEST_KEY_FROM_DB_123456"}
        with mock.patch("aiohttp.ClientSession.post") as mock_post:
            mock_resp = mock.AsyncMock()
            mock_resp.status = 200
            mock_resp.json = mock.AsyncMock(
                return_value={
                    "candidates": [
                        {"content": {"parts": [{"text": "TIÊU ĐỀ: 🇻🇳 Test\n\nNội dung dịch test."}]}}
                    ]
                }
            )
            mock_post.return_value.__aenter__.return_value = mock_resp

            result = await sbi.call_gemini_translate("Test prompt", cfg=cfg)
            assert result is not None
            assert "Test" in result
            called_url = mock_post.call_args.args[0]
            assert "AQ.TEST_KEY_FROM_DB_123456" in called_url

    asyncio.run(run())

