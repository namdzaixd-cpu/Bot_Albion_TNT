import asyncio
import random
from unittest import mock

import pytest

import cogs.werewolf as ww


def _make_started_game(role_map: dict[int, str]) -> ww.WerewolfGame:
    game = ww.WerewolfGame(guild_id=1, channel_id=100, host_id=next(iter(role_map)))
    for uid, role in role_map.items():
        game.players[uid] = ww.Player(user_id=uid, display_name=f"P{uid}", role=role, alive=True)
    game.begin_night()
    return game


def test_build_role_pool_balances_counts():
    for count in (5, 6, 7, 8, 9, 11, 12, 16):
        pool = ww.build_role_pool(count)
        assert len(pool) == count
        assert ww.ROLE_WEREWOLF in pool
        assert ww.ROLE_SEER in pool
        assert ww.ROLE_BODYGUARD in pool

    assert ww.build_role_pool(5).count(ww.ROLE_WEREWOLF) == 1
    assert ww.build_role_pool(7).count(ww.ROLE_WEREWOLF) == 2
    assert ww.ROLE_WITCH in ww.build_role_pool(7)
    assert ww.ROLE_HUNTER in ww.build_role_pool(9)
    assert ww.build_role_pool(12).count(ww.ROLE_WEREWOLF) == 3

    with pytest.raises(ValueError):
        ww.build_role_pool(4)
    with pytest.raises(ValueError):
        ww.build_role_pool(17)


def test_lobby_join_leave_and_start():
    game = ww.WerewolfGame(guild_id=1, channel_id=100, host_id=1)
    for uid in range(1, 5):
        ok, _ = game.add_player(uid, f"Player{uid}")
        assert ok
    ok, _ = game.start(rng=random.Random(42))
    assert not ok  # chưa đủ 5 người

    ok, _ = game.add_player(5, "Player5")
    assert ok
    ok, _ = game.start(rng=random.Random(42))
    assert ok
    assert game.phase == "NIGHT"
    assert game.day_number == 1
    assert game.start_event.is_set()
    assert len(game.alive_wolves()) == 1


def test_bodyguard_blocks_wolf_and_cannot_repeat_consecutive_night():
    game = _make_started_game({
        1: ww.ROLE_WEREWOLF,
        2: ww.ROLE_BODYGUARD,
        3: ww.ROLE_SEER,
        4: ww.ROLE_VILLAGER,
        5: ww.ROLE_VILLAGER,
    })
    assert game.submit_wolf_vote(1, 4)[0]
    assert game.submit_bodyguard(2, 4)[0]
    assert game.submit_seer(3, 1)[0]
    assert game.phase_event.is_set()

    deaths = game.resolve_night(rng=random.Random(1))
    assert deaths == []
    assert game.players[4].alive

    # Đêm 2: Bảo Vệ không thể chọn lại người chơi 4
    game.begin_night()
    ok, msg = game.submit_bodyguard(2, 4)
    assert not ok
    assert "2 đêm liên tiếp" in msg
    assert game.submit_bodyguard(2, 3)[0]


def test_witch_heal_and_poison_single_use():
    game = _make_started_game({
        1: ww.ROLE_WEREWOLF,
        2: ww.ROLE_WITCH,
        3: ww.ROLE_VILLAGER,
        4: ww.ROLE_VILLAGER,
        5: ww.ROLE_VILLAGER,
    })
    assert game.submit_wolf_vote(1, 3)[0]
    assert game.get_preview_wolf_victim() == 3

    ok, _ = game.submit_witch(2, heal=True)
    assert ok
    ok, _ = game.submit_witch(2, poison_target=5)
    assert ok
    assert game.phase_event.is_set()

    deaths = game.resolve_night(rng=random.Random(1))
    assert game.players[3].alive  # đã được Phù Thủy cứu
    assert not game.players[5].alive  # trúng độc
    assert deaths == [(5, "trúng độc của Phù Thủy")]
    assert not game.witch_heal_available
    assert not game.witch_poison_available

    # Đêm sau không thể dùng lại bình cứu hay bình độc
    game.begin_night()
    assert game.submit_wolf_vote(1, 3)[0]
    assert not game.submit_witch(2, heal=True)[0]
    assert not game.submit_witch(2, poison_target=4)[0]


def test_seer_identifies_wolf_and_only_once_per_night():
    game = _make_started_game({
        1: ww.ROLE_WEREWOLF,
        2: ww.ROLE_SEER,
        3: ww.ROLE_VILLAGER,
        4: ww.ROLE_VILLAGER,
        5: ww.ROLE_VILLAGER,
    })
    ok, msg = game.submit_seer(2, 1)
    assert ok and "MA SÓI" in msg
    ok2, _ = game.submit_seer(2, 3)
    assert not ok2


def test_hunter_shot_triggers_on_night_death_and_day_execution():
    # Chết ban đêm
    game = _make_started_game({
        1: ww.ROLE_WEREWOLF,
        2: ww.ROLE_HUNTER,
        3: ww.ROLE_VILLAGER,
        4: ww.ROLE_VILLAGER,
        5: ww.ROLE_VILLAGER,
    })
    assert game.submit_wolf_vote(1, 2)[0]
    deaths = game.resolve_night()
    assert deaths == [(2, "bị Ma Sói cắn")]
    assert game.pending_hunter_id == 2

    game.begin_hunter_shot()
    assert not game.submit_hunter_shot(3, 1)[0]  # người khác không được bắn
    assert game.submit_hunter_shot(2, 1)[0]
    shot_id = game.resolve_hunter_shot()
    assert shot_id == 1
    assert not game.players[1].alive
    assert game.check_winner() == ww.TEAM_VILLAGERS

    # Chết do bị treo cổ ban ngày
    game2 = _make_started_game({
        1: ww.ROLE_WEREWOLF,
        2: ww.ROLE_HUNTER,
        3: ww.ROLE_VILLAGER,
        4: ww.ROLE_VILLAGER,
        5: ww.ROLE_VILLAGER,
    })
    game2.begin_day_vote()
    assert game2.submit_day_vote(1, 2)[0]
    assert game2.submit_day_vote(3, 2)[0]
    assert game2.submit_day_vote(4, 2)[0]
    executed, tally = game2.resolve_day_vote()
    assert executed == 2 and tally[2] == 3
    assert game2.pending_hunter_id == 2


def test_day_vote_tie_executes_nobody_and_dead_cannot_vote():
    game = _make_started_game({
        1: ww.ROLE_WEREWOLF,
        2: ww.ROLE_VILLAGER,
        3: ww.ROLE_VILLAGER,
        4: ww.ROLE_VILLAGER,
        5: ww.ROLE_VILLAGER,
    })
    game.players[5].alive = False
    game.begin_day_vote()
    assert not game.submit_day_vote(5, 1)[0]
    assert game.submit_day_vote(1, 2)[0]
    assert game.submit_day_vote(2, 1)[0]
    assert game.submit_day_vote(3, None)[0]
    assert game.submit_day_vote(4, None)[0]
    assert game.phase_event.is_set()

    executed, tally = game.resolve_day_vote()
    assert executed is None
    assert tally == {2: 1, 1: 1}


def test_win_conditions_and_skip_discuss_majority():
    game = _make_started_game({
        1: ww.ROLE_WEREWOLF,
        2: ww.ROLE_WEREWOLF,
        3: ww.ROLE_VILLAGER,
        4: ww.ROLE_VILLAGER,
        5: ww.ROLE_VILLAGER,
    })
    assert game.check_winner() is None

    game.begin_day_discuss()
    assert game.vote_skip_discuss(1)[0]
    assert game.vote_skip_discuss(2)[0]
    assert not game.phase_event.is_set()
    assert game.vote_skip_discuss(3)[0]  # 3/5 -> quá bán
    assert game.phase_event.is_set()

    # Loại 1 Dân -> còn 2 Sói vs 2 Dân => Sói thắng
    game.players[5].alive = False
    assert game.check_winner() == ww.TEAM_WOLVES


def test_cog_registers_masoi_group_and_unload_cancels_tasks():
    async def run():
        cog = ww.WerewolfCog(mock.Mock())
        assert cog.masoi_group.name == "masoi"
        game = ww.WerewolfGame(guild_id=1, channel_id=999, host_id=1)
        game.task = asyncio.create_task(asyncio.sleep(60))
        cog.active_games[999] = game

        await cog.cog_unload()
        assert cog.active_games == {}
        assert game.cancelled
        await asyncio.sleep(0)
        assert game.task.cancelled()

    asyncio.run(run())
