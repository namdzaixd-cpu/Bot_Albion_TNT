import asyncio
import copy
from types import SimpleNamespace
from unittest import mock

import discord

import cogs.confession as cfs


def test_parse_cfs_number_and_sanitize_image_url():
    assert cfs.parse_cfs_number("1") == 1
    assert cfs.parse_cfs_number("#CFS-042") == 42
    assert cfs.parse_cfs_number("cfs 7") == 7
    assert cfs.parse_cfs_number("0") is None
    assert cfs.parse_cfs_number("abc") is None

    assert cfs.sanitize_image_url("https://example.com/a.png") == "https://example.com/a.png"
    assert cfs.sanitize_image_url("http://example.com/b.jpg") == "http://example.com/b.jpg"
    assert cfs.sanitize_image_url("javascript:alert(1)") is None
    assert cfs.sanitize_image_url("") is None


def test_per_post_aliases_stable_and_isolated():
    post1 = {"author_id": 100, "aliases": {"100": cfs.OWNER_ALIAS}, "next_anon_index": 1}
    post2 = {"author_id": 200, "aliases": {"200": cfs.OWNER_ALIAS}, "next_anon_index": 1}

    assert cfs.get_or_assign_alias(post1, 100) == "👤 Chủ thớt"
    assert cfs.get_or_assign_alias(post1, 200) == "🎭 Ẩn danh #1"
    assert cfs.get_or_assign_alias(post1, 300) == "🎭 Ẩn danh #2"
    # Lặp lại trong cùng bài phải giữ nguyên số
    assert cfs.get_or_assign_alias(post1, 200) == "🎭 Ẩn danh #1"

    # Sang bài khác cùng user 300 nhưng là Ẩn danh #1 (khác bài 1)
    assert cfs.get_or_assign_alias(post2, 300) == "🎭 Ẩn danh #1"
    assert cfs.get_or_assign_alias(post2, 100) == "🎭 Ẩn danh #2"


def test_strict_owner_only_privacy(monkeypatch):
    monkeypatch.delenv("CONFESSION_OWNER_ID", raising=False)
    cfg = {"owner_id": 999}
    assert cfs.is_confession_owner(999, cfg) is True
    assert cfs.is_confession_owner(111, cfg) is False

    # Biến môi trường ưu tiên khóa cứng
    monkeypatch.setenv("CONFESSION_OWNER_ID", "777")
    assert cfs.is_confession_owner(777, cfg) is True
    assert cfs.is_confession_owner(999, cfg) is False


def test_create_post_and_owner_dm_and_cooldown(monkeypatch):
    monkeypatch.delenv("CONFESSION_OWNER_ID", raising=False)

    async def run():
        stored = cfs._default_config()
        stored["owner_id"] = 777
        stored["forum_channel_id"] = 5000
        stored["cooldown_seconds"] = 300

        bot = mock.Mock()
        owner_user = mock.Mock(send=mock.AsyncMock())
        bot.get_user.return_value = owner_user
        cog = cfs.ConfessionCog(bot)

        fake_tag = SimpleNamespace(name="⚠️ Khiếu nại")
        fake_thread = SimpleNamespace(id=8001, mention="<#8001>", jump_url="https://discord.com/channels/1/8001")
        fake_starter = SimpleNamespace(id=9001)
        forum = mock.Mock(spec=discord.ForumChannel)
        forum.id = 5000
        forum.available_tags = [fake_tag]
        forum.create_thread = mock.AsyncMock(return_value=SimpleNamespace(thread=fake_thread, message=fake_starter))

        guild = mock.Mock()
        guild.get_channel.return_value = forum

        inter = mock.Mock()
        inter.guild = guild
        inter.user = SimpleNamespace(id=123, mention="<@123>")

        async def fake_load(path, default_factory):
            return copy.deepcopy(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        with (
            mock.patch.object(cfs, "load_json_async", side_effect=fake_load),
            mock.patch.object(cfs, "save_json_async", side_effect=fake_save),
        ):
            ok, msg = await cog.create_confession_post(
                interaction=inter,
                category_key="khieu_nai",
                title="Góp ý chia loot",
                content="Mong ban quản trị xem xét lại cách chia loot.",
            )
            assert ok is True
            assert "#CFS-001" in msg
            assert stored["next_number"] == 2
            assert "8001" in stored["posts"]
            assert stored["posts"]["8001"]["author_id"] == 123

            # Forum tag khớp tự động & không cho phép mention @everyone
            call_kw = forum.create_thread.call_args.kwargs
            assert call_kw["applied_tags"] == [fake_tag]
            assert call_kw["allowed_mentions"].everyone is False

            # DM bí mật đã gửi cho duy nhất Owner ID
            owner_user.send.assert_awaited_once()
            dm_embed = owner_user.send.call_args.kwargs["embed"]
            assert "123" in dm_embed.fields[0].value

            # Gửi bài tiếp ngay lập tức -> dính cooldown
            ok2, msg2 = await cog.create_confession_post(
                interaction=inter,
                category_key="gop_y",
                title="Spam",
                content="Test spam",
            )
            assert ok2 is False
            assert "giây" in msg2

    asyncio.run(run())


def test_anonymous_comment_nested_reply_and_dm_notifications(monkeypatch):
    monkeypatch.delenv("CONFESSION_OWNER_ID", raising=False)

    async def run():
        stored = cfs._default_config()
        stored["owner_id"] = 777
        stored["posts"]["8001"] = {
            "cfs_number": 1,
            "category": "gop_y",
            "title": "Test",
            "author_id": 100,
            "starter_message_id": 9001,
            "aliases": {"100": cfs.OWNER_ALIAS, "200": "🎭 Ẩn danh #1"},
            "next_anon_index": 2,
            "comments": {
                "9100": {"author_id": 200, "alias": "🎭 Ẩn danh #1", "reply_to_msg_id": None, "deleted": False}
            },
        }

        dm_users = {
            777: mock.Mock(send=mock.AsyncMock()),
            100: mock.Mock(send=mock.AsyncMock()),
            200: mock.Mock(send=mock.AsyncMock()),
        }
        bot = mock.Mock()
        bot.get_user.side_effect = lambda uid: dm_users.get(uid)
        cog = cfs.ConfessionCog(bot)

        sent_msg = SimpleNamespace(id=9200, jump_url="https://discord.com/channels/1/8001/9200")
        thread = mock.Mock(spec=discord.Thread)
        thread.id = 8001
        thread.send = mock.AsyncMock(return_value=sent_msg)

        target_comment_msg = SimpleNamespace(id=9100)
        inter = mock.Mock()
        inter.channel = thread
        inter.user = SimpleNamespace(id=300, mention="<@300>")

        async def fake_load(path, default_factory):
            return copy.deepcopy(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        with (
            mock.patch.object(cfs, "load_json_async", side_effect=fake_load),
            mock.patch.object(cfs, "save_json_async", side_effect=fake_save),
        ):
            ok, status = await cog.create_anonymous_comment(
                interaction=inter,
                content="Tôi đồng ý với Ẩn danh #1!",
                reply_to_message=target_comment_msg,
            )

        assert ok is True
        assert "🎭 Ẩn danh #2" in status
        # Phải reply trực tiếp (reference) tin nhắn 9100
        send_kw = thread.send.call_args.kwargs
        assert send_kw["reference"] is target_comment_msg
        assert send_kw["mention_author"] is False
        assert "Trả lời **🎭 Ẩn danh #1**" in send_kw["embed"].description

        # Owner nhận DM có ID thật 300
        dm_users[777].send.assert_awaited_once()
        assert "300" in dm_users[777].send.call_args.kwargs["embed"].fields[0].value

        # Chủ thớt (100) và người bị reply (200) nhận chuông DM nhưng KHÔNG lộ ID 300
        dm_users[200].send.assert_awaited_once()
        dm_users[100].send.assert_awaited_once()
        assert "300" not in dm_users[200].send.call_args.kwargs["embed"].description
        assert "🎭 Ẩn danh #2" in dm_users[200].send.call_args.kwargs["embed"].description

    asyncio.run(run())


def test_public_surface_hides_all_inspect_buttons_and_commands():
    async def run():
        bot = mock.Mock()
        cog = cfs.ConfessionCog(bot)

        panel_view = cfs.ConfessionPanelView(cog)
        panel_labels = [item.label for item in panel_view.children]
        assert panel_labels == ["Đăng Bài Ẩn Danh"]

        post_view = cfs.ConfessionPostView(cog)
        labels = [item.label for item in post_view.children]
        assert labels == ["Comment ẩn danh", "Xóa bài"]
        assert all("soi" not in (lbl or "").lower() for lbl in labels)

        # Không tồn tại slash command cfs_check hay cfs_owner công khai
        cmd_names = {cmd.name for cmd in cog.get_app_commands()}
        assert "cfs_check" not in cmd_names
        assert "cfs_owner" not in cmd_names
        assert {"confess", "cfs_reply", "cfs_setup"}.issubset(cmd_names)

        # Kiểm tra Modal on_submit dùng defer(ephemeral=True, thinking=True) để không sửa đè Panel
        modal = cfs.ConfessionModal(cog, "confession")
        modal.title_input._value = "Tiêu đề"
        modal.content_input._value = "Nội dung"
        modal.image_input._value = ""
        inter = mock.Mock()
        inter.response = mock.Mock(defer=mock.AsyncMock())
        inter.edit_original_response = mock.AsyncMock()
        with mock.patch.object(cog, "create_confession_post", new=mock.AsyncMock(return_value=(True, "OK"))):
            await modal.on_submit(inter)
        inter.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)

    asyncio.run(run())


def test_dm_inspect_and_delete_permissions(monkeypatch):
    monkeypatch.delenv("CONFESSION_OWNER_ID", raising=False)

    async def run():
        stored = cfs._default_config()
        stored["owner_id"] = 777
        stored["posts"]["8001"] = {
            "cfs_number": 1,
            "category": "gop_y",
            "title": "Test",
            "author_id": 100,
            "aliases": {"100": cfs.OWNER_ALIAS, "200": "🎭 Ẩn danh #1"},
            "next_anon_index": 2,
            "comments": {
                "9100": {"author_id": 200, "alias": "🎭 Ẩn danh #1", "reply_to_msg_id": None, "deleted": False}
            },
        }
        bot = mock.Mock()
        cog = cfs.ConfessionCog(bot)

        async def fake_load(path, default_factory):
            return copy.deepcopy(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        dm_embed = discord.Embed(title="Log")
        dm_embed.set_footer(text="Thread ID: 8001 • Tuyệt mật — Chỉ mình bạn thấy")
        dm_msg = SimpleNamespace(embeds=[dm_embed])

        with (
            mock.patch.object(cfs, "load_json_async", side_effect=fake_load),
            mock.patch.object(cfs, "save_json_async", side_effect=fake_save),
        ):
            # Người khác (user 555) bấm nút DM inspect -> BỊ CHẶN
            inter_gm = mock.Mock(user=SimpleNamespace(id=555), message=dm_msg)
            inter_gm.response = mock.Mock(send_message=mock.AsyncMock())
            await cog.handle_dm_inspect(inter_gm)
            assert "Không có quyền" in inter_gm.response.send_message.call_args.args[0]

            # Owner (user 777) bấm nút DM inspect -> THÀNH CÔNG
            inter_owner = mock.Mock(user=SimpleNamespace(id=777), message=dm_msg)
            inter_owner.response = mock.Mock(send_message=mock.AsyncMock())
            await cog.handle_dm_inspect(inter_owner)
            embed = inter_owner.response.send_message.call_args.kwargs["embed"]
            assert "<@100>" in embed.fields[0].value
            assert "<@200>" in embed.fields[1].value

            # Người khác (user 100) xóa comment của user 200 -> BỊ CHẶN
            fake_msg = mock.Mock(id=9100, delete=mock.AsyncMock())
            inter_other = mock.Mock(channel_id=8001, user=SimpleNamespace(id=100), message=fake_msg)
            inter_other.response = mock.Mock(send_message=mock.AsyncMock())
            await cog.handle_delete_comment(inter_other)
            fake_msg.delete.assert_not_awaited()

            # Chính chủ (user 200) xóa comment của mình -> THÀNH CÔNG
            inter_self = mock.Mock(channel_id=8001, user=SimpleNamespace(id=200), message=fake_msg)
            inter_self.response = mock.Mock(defer=mock.AsyncMock())
            inter_self.edit_original_response = mock.AsyncMock()
            await cog.handle_delete_comment(inter_self)
            fake_msg.delete.assert_awaited_once()
            assert stored["posts"]["8001"]["comments"]["9100"]["deleted"] is True

    asyncio.run(run())


def test_dm_claim_lookup_and_silence_for_strangers(monkeypatch):
    monkeypatch.delenv("CONFESSION_OWNER_ID", raising=False)

    async def run():
        stored = cfs._default_config()
        stored["posts"]["8001"] = {
            "cfs_number": 1,
            "category": "gop_y",
            "title": "Góp ý CTA",
            "author_id": 100,
            "aliases": {"100": cfs.OWNER_ALIAS, "200": "🎭 Ẩn danh #1"},
            "next_anon_index": 2,
            "comments": {},
        }
        bot = mock.Mock()
        bot.user = SimpleNamespace(id=9999)
        cog = cfs.ConfessionCog(bot)

        async def fake_load(path, default_factory):
            return copy.deepcopy(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        dm_chan = mock.Mock(spec=discord.DMChannel)
        dm_chan.send = mock.AsyncMock()

        with (
            mock.patch.object(cfs, "load_json_async", side_effect=fake_load),
            mock.patch.object(cfs, "save_json_async", side_effect=fake_save),
        ):
            # 1. Nhận quyền lần đầu qua DM '!cfs_claim'
            msg_claim = SimpleNamespace(
                author=SimpleNamespace(id=777, mention="<@777>"),
                channel=dm_chan,
                content="!cfs_claim",
            )
            await cog.on_message(msg_claim)
            assert stored["owner_id"] == 777
            dm_chan.send.assert_awaited_once()
            dm_chan.send.reset_mock()

            # 2. Người lạ (888) nhắn DM '!cfs_claim' hoặc '1' hoặc 'list' -> IM LẶNG HOÀN TOÀN
            for content in ("!cfs_claim", "1", "list"):
                stranger_msg = SimpleNamespace(
                    author=SimpleNamespace(id=888, mention="<@888>"),
                    channel=dm_chan,
                    content=content,
                )
                await cog.on_message(stranger_msg)
            dm_chan.send.assert_not_awaited()
            assert stored["owner_id"] == 777

            # 3. Owner (777) nhắn '1' vào DM -> nhận bảng danh tính bài #CFS-001
            owner_lookup = SimpleNamespace(
                author=SimpleNamespace(id=777, mention="<@777>"),
                channel=dm_chan,
                content="1",
            )
            await cog.on_message(owner_lookup)
            dm_chan.send.assert_awaited_once()
            sent_embed = dm_chan.send.call_args.kwargs["embed"]
            assert "#CFS-001" in sent_embed.title
            assert "<@100>" in sent_embed.fields[0].value
            dm_chan.send.reset_mock()

            # 4. Owner (777) nhắn 'list' vào DM -> nhận danh sách bài gần nhất
            owner_list = SimpleNamespace(
                author=SimpleNamespace(id=777, mention="<@777>"),
                channel=dm_chan,
                content="list",
            )
            await cog.on_message(owner_list)
            dm_chan.send.assert_awaited_once()
            list_embed = dm_chan.send.call_args.kwargs["embed"]
            assert "Góp ý CTA" in list_embed.description

    asyncio.run(run())


def test_first_post_succeeds_when_vm_monotonic_uptime_below_cooldown(monkeypatch):
    """Đảm bảo trên VM/container mới boot (time.monotonic() < 300s), bài đầu không bị dính cooldown oan."""
    monkeypatch.delenv("CONFESSION_OWNER_ID", raising=False)
    monkeypatch.setattr(cfs.time, "monotonic", lambda: 10.0)

    async def run():
        stored = cfs._default_config()
        stored["owner_id"] = 777
        stored["forum_channel_id"] = 5000
        stored["cooldown_seconds"] = 300

        bot = mock.Mock()
        bot.get_user.return_value = mock.Mock(send=mock.AsyncMock())
        cog = cfs.ConfessionCog(bot)

        fake_thread = SimpleNamespace(id=8099, mention="<#8099>", jump_url="https://discord.com/channels/1/8099")
        forum = mock.Mock(spec=discord.ForumChannel)
        forum.id = 5000
        forum.available_tags = []
        forum.create_thread = mock.AsyncMock(
            return_value=SimpleNamespace(thread=fake_thread, message=SimpleNamespace(id=9099))
        )
        guild = mock.Mock()
        guild.get_channel.return_value = forum
        inter = mock.Mock(guild=guild, user=SimpleNamespace(id=456, mention="<@456>"))

        async def fake_load(path, default_factory):
            return copy.deepcopy(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        with (
            mock.patch.object(cfs, "load_json_async", side_effect=fake_load),
            mock.patch.object(cfs, "save_json_async", side_effect=fake_save),
        ):
            ok1, _ = await cog.create_confession_post(
                interaction=inter,
                category_key="confession",
                title="Bài đầu trên VM mới boot",
                content="Nội dung kiểm thử uptime thấp.",
            )
            assert ok1 is True

            ok2, msg2 = await cog.create_confession_post(
                interaction=inter,
                category_key="confession",
                title="Bài thứ hai ngay lập tức",
                content="Phải dính cooldown 300s.",
            )
            assert ok2 is False
            assert "giây" in msg2

    asyncio.run(run())
