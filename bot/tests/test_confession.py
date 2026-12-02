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


def test_inspect_and_delete_permissions(monkeypatch):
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

        with (
            mock.patch.object(cfs, "load_json_async", side_effect=fake_load),
            mock.patch.object(cfs, "save_json_async", side_effect=fake_save),
        ):
            # Officer/GM (user 555) bấm Soi danh tính -> BỊ CHẶN
            inter_gm = mock.Mock(channel_id=8001, user=SimpleNamespace(id=555))
            inter_gm.response = mock.Mock(send_message=mock.AsyncMock())
            await cog.handle_inspect_post(inter_gm)
            assert "Chủ sở hữu tối cao" in inter_gm.response.send_message.call_args.args[0]

            # Owner (user 777) bấm Soi danh tính -> THÀNH CÔNG
            inter_owner = mock.Mock(channel_id=8001, user=SimpleNamespace(id=777))
            inter_owner.response = mock.Mock(send_message=mock.AsyncMock())
            await cog.handle_inspect_post(inter_owner)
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


def test_cfs_owner_first_claim_and_lock(monkeypatch):
    monkeypatch.delenv("CONFESSION_OWNER_ID", raising=False)

    async def run():
        stored = cfs._default_config()
        bot = mock.Mock()
        cog = cfs.ConfessionCog(bot)

        async def fake_load(path, default_factory):
            return copy.deepcopy(stored)

        async def fake_save(data, path):
            stored.clear()
            stored.update(data)

        with (
            mock.patch.object(cfs, "load_json_async", side_effect=fake_load),
            mock.patch.object(cfs, "save_json_async", side_effect=fake_save),
        ):
            # Lần đầu tiên chưa có owner -> user 777 tự nhận
            inter1 = mock.Mock(user=SimpleNamespace(id=777, mention="<@777>"))
            inter1.response = mock.Mock(defer=mock.AsyncMock())
            inter1.edit_original_response = mock.AsyncMock()
            await cog.cfs_owner_cmd.callback(cog, inter1)
            assert stored["owner_id"] == 777

            # Sau khi đã khóa -> người khác (888) gọi /cfs_owner bị từ chối
            inter2 = mock.Mock(user=SimpleNamespace(id=888, mention="<@888>"))
            inter2.response = mock.Mock(defer=mock.AsyncMock())
            inter2.edit_original_response = mock.AsyncMock()
            await cog.cfs_owner_cmd.callback(cog, inter2)
            assert stored["owner_id"] == 777
            assert "Chỉ Chủ sở hữu hiện tại" in inter2.edit_original_response.call_args.kwargs["content"]

    asyncio.run(run())
