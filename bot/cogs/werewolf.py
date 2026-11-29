from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, field
import random
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.permissions import is_officer

# ==============================================================================
# HỆ THỐNG: GAME MA SÓI (WEREWOLF) — PHASE 1 (MVP)
# - Chạy trong Thread riêng (fallback kênh hiện tại nếu thiếu quyền tạo thread).
# - Xem vai trò & thao tác kỹ năng đêm qua Ephemeral (không lỗi khóa DM).
# - 6 vai cốt lõi: Ma Sói, Dân Làng, Tiên Tri, Bảo Vệ, Phù Thủy, Thợ Săn.
# ==============================================================================

ROLE_WEREWOLF = "werewolf"
ROLE_VILLAGER = "villager"
ROLE_SEER = "seer"
ROLE_BODYGUARD = "bodyguard"
ROLE_WITCH = "witch"
ROLE_HUNTER = "hunter"

TEAM_WOLVES = "wolves"
TEAM_VILLAGERS = "villagers"

ROLE_INFO: dict[str, dict[str, str]] = {
    ROLE_WEREWOLF: {
        "name": "🐺 Ma Sói",
        "team": TEAM_WOLVES,
        "desc": "Mỗi đêm cùng đồng bọn chọn 1 người để cắn. Thắng khi số Sói ≥ số Dân còn sống.",
    },
    ROLE_VILLAGER: {
        "name": "🧑‍🌾 Dân Làng",
        "team": TEAM_VILLAGERS,
        "desc": "Không có kỹ năng ban đêm. Ban ngày hãy suy luận và bỏ phiếu treo cổ Ma Sói.",
    },
    ROLE_SEER: {
        "name": "🔮 Tiên Tri",
        "team": TEAM_VILLAGERS,
        "desc": "Mỗi đêm soi 1 người sống để biết họ có phải Ma Sói hay không.",
    },
    ROLE_BODYGUARD: {
        "name": "🛡️ Bảo Vệ",
        "team": TEAM_VILLAGERS,
        "desc": "Mỗi đêm bảo vệ 1 người khỏi bị Ma Sói cắn (không bảo vệ cùng 1 người 2 đêm liên tiếp).",
    },
    ROLE_WITCH: {
        "name": "🧪 Phù Thủy",
        "team": TEAM_VILLAGERS,
        "desc": "Có 1 Bình Cứu (cứu nạn nhân bị Sói cắn đêm đó) và 1 Bình Độc (giết 1 người bất kỳ). Mỗi bình dùng 1 lần/ván.",
    },
    ROLE_HUNTER: {
        "name": "🏹 Thợ Săn",
        "team": TEAM_VILLAGERS,
        "desc": "Khi bị loại (bị cắn, bị độc hoặc bị treo cổ), được chọn bắn kéo theo 1 người còn sống.",
    },
}

MIN_PLAYERS = 5
MAX_PLAYERS = 16
MAX_GAMES_PER_GUILD = 2

LOBBY_TIMEOUT = 600       # 10 phút tự hủy sảnh nếu chưa bắt đầu
NIGHT_DURATION = 55       # giây cho pha ban đêm
DISCUSS_DURATION = 120    # giây thảo luận ban ngày
VOTE_DURATION = 45        # giây bỏ phiếu treo cổ
HUNTER_DURATION = 30      # giây để Thợ Săn chọn mục tiêu


def build_role_pool(player_count: int) -> list[str]:
    """Tự động cân bằng bộ vai theo số người chơi (5..16)."""
    if player_count < MIN_PLAYERS:
        raise ValueError(f"Cần tối thiểu {MIN_PLAYERS} người chơi.")
    if player_count > MAX_PLAYERS:
        raise ValueError(f"Tối đa {MAX_PLAYERS} người chơi mỗi ván.")

    if player_count <= 6:
        roles = [ROLE_WEREWOLF, ROLE_SEER, ROLE_BODYGUARD]
    elif player_count <= 8:
        roles = [ROLE_WEREWOLF, ROLE_WEREWOLF, ROLE_SEER, ROLE_BODYGUARD, ROLE_WITCH]
    elif player_count <= 11:
        roles = [
            ROLE_WEREWOLF, ROLE_WEREWOLF,
            ROLE_SEER, ROLE_BODYGUARD, ROLE_WITCH, ROLE_HUNTER,
        ]
    else:
        roles = [
            ROLE_WEREWOLF, ROLE_WEREWOLF, ROLE_WEREWOLF,
            ROLE_SEER, ROLE_BODYGUARD, ROLE_WITCH, ROLE_HUNTER,
        ]

    while len(roles) < player_count:
        roles.append(ROLE_VILLAGER)
    return roles


@dataclass
class Player:
    user_id: int
    display_name: str
    role: str = ROLE_VILLAGER
    alive: bool = True

    @property
    def is_wolf(self) -> bool:
        return self.role == ROLE_WEREWOLF


@dataclass
class WerewolfGame:
    guild_id: int
    channel_id: int
    host_id: int
    players: dict[int, Player] = field(default_factory=dict)
    phase: str = "LOBBY"  # LOBBY | NIGHT | HUNTER_SHOT | DAY_DISCUSS | DAY_VOTE | ENDED
    day_number: int = 0
    winner: Optional[str] = None

    # Trạng thái ban đêm
    wolf_votes: dict[int, int] = field(default_factory=dict)
    bodyguard_target: Optional[int] = None
    last_bodyguard_target: Optional[int] = None
    seer_checked: bool = False
    seer_target: Optional[int] = None
    witch_heal_available: bool = True
    witch_poison_available: bool = True
    witch_healed_tonight: bool = False
    witch_poison_target: Optional[int] = None
    witch_done: bool = False

    # Trạng thái ban ngày
    skip_discuss_votes: set[int] = field(default_factory=set)
    day_votes: dict[int, Optional[int]] = field(default_factory=dict)

    # Trạng thái Thợ Săn
    pending_hunter_id: Optional[int] = None
    hunter_shot_target: Optional[int] = None
    hunter_done: bool = False

    # Runtime sync
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    phase_event: asyncio.Event = field(default_factory=asyncio.Event)
    start_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancelled: bool = False
    task: Optional[asyncio.Task] = None
    control_message_id: Optional[int] = None

    # ── Helpers truy vấn ──────────────────────────────────────────────────────

    def alive_players(self) -> list[Player]:
        return [p for p in self.players.values() if p.alive]

    def alive_wolves(self) -> list[Player]:
        return [p for p in self.players.values() if p.alive and p.is_wolf]

    def alive_by_role(self, role: str) -> list[Player]:
        return [p for p in self.players.values() if p.alive and p.role == role]

    def format_name(self, user_id: int) -> str:
        p = self.players.get(user_id)
        return p.display_name if p else f"<@{user_id}>"

    # ── Lobby ─────────────────────────────────────────────────────────────────

    def add_player(self, user_id: int, display_name: str) -> tuple[bool, str]:
        if self.phase != "LOBBY":
            return False, "Ván chơi đã bắt đầu, không thể tham gia thêm."
        if user_id in self.players:
            return False, "Bạn đã có mặt trong sảnh chờ rồi."
        if len(self.players) >= MAX_PLAYERS:
            return False, f"Phòng đã đầy (tối đa {MAX_PLAYERS} người)."
        self.players[user_id] = Player(user_id=user_id, display_name=display_name)
        return True, f"Đã tham gia sảnh chờ ({len(self.players)}/{MAX_PLAYERS})."

    def remove_player(self, user_id: int) -> tuple[bool, str]:
        if self.phase != "LOBBY":
            return False, "Ván chơi đã bắt đầu, không thể rời phòng."
        if user_id not in self.players:
            return False, "Bạn chưa có trong sảnh chờ."
        del self.players[user_id]
        if user_id == self.host_id and self.players:
            self.host_id = next(iter(self.players))
        return True, f"Đã rời sảnh chờ ({len(self.players)}/{MAX_PLAYERS})."

    def start(self, rng: Optional[random.Random] = None) -> tuple[bool, str]:
        if self.phase != "LOBBY":
            return False, "Ván chơi không ở trạng thái sảnh chờ."
        if len(self.players) < MIN_PLAYERS:
            return False, f"Cần tối thiểu {MIN_PLAYERS} người chơi để bắt đầu (hiện có {len(self.players)})."
        shuffler = rng or random
        roles = build_role_pool(len(self.players))
        shuffler.shuffle(roles)
        for player, role in zip(self.players.values(), roles):
            player.role = role
            player.alive = True
        self.day_number = 0
        self.winner = None
        self.last_bodyguard_target = None
        self.witch_heal_available = True
        self.witch_poison_available = True
        self.begin_night()
        self.start_event.set()
        return True, "Ván chơi bắt đầu!"

    # ── Ban Đêm ───────────────────────────────────────────────────────────────

    def begin_night(self) -> None:
        self.day_number += 1
        self.phase = "NIGHT"
        self.wolf_votes.clear()
        self.bodyguard_target = None
        self.seer_checked = False
        self.seer_target = None
        self.witch_healed_tonight = False
        self.witch_poison_target = None
        self.witch_done = False
        self.pending_hunter_id = None
        self.hunter_shot_target = None
        self.hunter_done = False
        self.phase_event.clear()

    def _compute_wolf_target(self, rng: Optional[random.Random] = None) -> Optional[int]:
        valid_votes = [
            target for wolf_id, target in self.wolf_votes.items()
            if wolf_id in self.players and self.players[wolf_id].alive
            and target in self.players and self.players[target].alive
        ]
        if not valid_votes:
            return None
        counts = Counter(valid_votes)
        max_votes = max(counts.values())
        top_targets = [uid for uid, cnt in counts.items() if cnt == max_votes]
        if len(top_targets) == 1:
            return top_targets[0]
        chooser = rng or random
        return chooser.choice(top_targets)

    def get_preview_wolf_victim(self) -> Optional[int]:
        """Cho Phù Thủy thấy ai đang bị Sói nhắm cắn (chỉ khi Sói đã có phiếu và chưa bị Bảo Vệ chặn)."""
        if not self.wolf_votes:
            return None
        counts = Counter(self.wolf_votes.values())
        max_votes = max(counts.values())
        top_targets = [uid for uid, cnt in counts.items() if cnt == max_votes]
        if len(top_targets) != 1:
            return None
        target = top_targets[0]
        if target == self.bodyguard_target:
            return None
        return target

    def is_night_ready(self) -> bool:
        if self.phase != "NIGHT":
            return False
        wolves = self.alive_wolves()
        if any(w.user_id not in self.wolf_votes for w in wolves):
            return False
        if self.alive_by_role(ROLE_BODYGUARD) and self.bodyguard_target is None:
            return False
        if self.alive_by_role(ROLE_SEER) and not self.seer_checked:
            return False
        if self.alive_by_role(ROLE_WITCH):
            has_potion = self.witch_heal_available or self.witch_poison_available
            if has_potion and not self.witch_done:
                return False
        return True

    def _check_night_advance(self) -> None:
        if self.is_night_ready():
            self.phase_event.set()

    def submit_wolf_vote(self, wolf_id: int, target_id: int) -> tuple[bool, str]:
        if self.phase != "NIGHT":
            return False, "Hiện không phải ban đêm."
        wolf = self.players.get(wolf_id)
        if not wolf or not wolf.alive or not wolf.is_wolf:
            return False, "Bạn không phải Ma Sói còn sống."
        target = self.players.get(target_id)
        if not target or not target.alive:
            return False, "Mục tiêu không hợp lệ hoặc đã chết."
        if target.is_wolf:
            return False, "Không thể chọn cắn đồng bọn Ma Sói."
        self.wolf_votes[wolf_id] = target_id
        self._check_night_advance()
        return True, f"🐺 Bạn đã chọn cắn **{target.display_name}**."

    def submit_bodyguard(self, bg_id: int, target_id: int) -> tuple[bool, str]:
        if self.phase != "NIGHT":
            return False, "Hiện không phải ban đêm."
        bg = self.players.get(bg_id)
        if not bg or not bg.alive or bg.role != ROLE_BODYGUARD:
            return False, "Bạn không phải Bảo Vệ còn sống."
        target = self.players.get(target_id)
        if not target or not target.alive:
            return False, "Mục tiêu không hợp lệ hoặc đã chết."
        if self.last_bodyguard_target is not None and target_id == self.last_bodyguard_target:
            return False, "Không thể bảo vệ cùng một người 2 đêm liên tiếp."
        self.bodyguard_target = target_id
        self._check_night_advance()
        return True, f"🛡️ Đêm nay bạn sẽ bảo vệ **{target.display_name}**."

    def submit_seer(self, seer_id: int, target_id: int) -> tuple[bool, str]:
        if self.phase != "NIGHT":
            return False, "Hiện không phải ban đêm."
        seer = self.players.get(seer_id)
        if not seer or not seer.alive or seer.role != ROLE_SEER:
            return False, "Bạn không phải Tiên Tri còn sống."
        if self.seer_checked:
            return False, "Đêm nay bạn đã dùng quyền soi rồi."
        target = self.players.get(target_id)
        if not target or not target.alive or target_id == seer_id:
            return False, "Mục tiêu soi không hợp lệ."
        self.seer_checked = True
        self.seer_target = target_id
        self._check_night_advance()
        verdict = "🐺 **LÀ MA SÓI!**" if target.is_wolf else "🧑‍🌾 **KHÔNG phải Ma Sói** (phe Dân làng)."
        return True, f"🔮 Kết quả soi **{target.display_name}**: {verdict}"

    def submit_witch(
        self,
        witch_id: int,
        *,
        heal: bool = False,
        poison_target: Optional[int] = None,
        skip: bool = False,
    ) -> tuple[bool, str]:
        if self.phase != "NIGHT":
            return False, "Hiện không phải ban đêm."
        witch = self.players.get(witch_id)
        if not witch or not witch.alive or witch.role != ROLE_WITCH:
            return False, "Bạn không phải Phù Thủy còn sống."

        if skip:
            self.witch_done = True
            self._check_night_advance()
            return True, "🧪 Bạn đã kết thúc lượt Phù Thủy đêm nay."

        notes: list[str] = []
        if heal:
            if not self.witch_heal_available:
                return False, "Bạn đã dùng hết Bình Cứu rồi."
            if self.witch_healed_tonight:
                return False, "Bạn đã chọn dùng Bình Cứu đêm nay rồi."
            victim = self.get_preview_wolf_victim()
            if victim is None:
                return False, "Hiện chưa xác định được nạn nhân bị Sói cắn (hoặc người đó đã được Bảo Vệ)."
            self.witch_healed_tonight = True
            notes.append(f"💚 Đã dùng **Bình Cứu** cho **{self.format_name(victim)}**.")

        if poison_target is not None:
            if not self.witch_poison_available:
                return False, "Bạn đã dùng hết Bình Độc rồi."
            if self.witch_poison_target is not None:
                return False, "Đêm nay bạn đã chọn dùng Bình Độc rồi."
            target = self.players.get(poison_target)
            if not target or not target.alive or poison_target == witch_id:
                return False, "Mục tiêu đầu độc không hợp lệ."
            self.witch_poison_target = poison_target
            notes.append(f"☠️ Đã dùng **Bình Độc** lên **{target.display_name}**.")

        if not notes:
            return False, "Chưa chọn hành động nào."

        # Nếu đã hết sạch khả năng hành động thêm trong đêm này thì tự đánh dấu xong
        can_still_heal = self.witch_heal_available and not self.witch_healed_tonight
        can_still_poison = self.witch_poison_available and self.witch_poison_target is None
        if not can_still_heal and not can_still_poison:
            self.witch_done = True
            self._check_night_advance()
        return True, "\n".join(notes)

    def resolve_night(self, rng: Optional[random.Random] = None) -> list[tuple[int, str]]:
        """Giải quyết kết quả ban đêm. Trả danh sách (user_id, nguyên_nhân)."""
        deaths: list[tuple[int, str]] = []
        wolf_victim = self._compute_wolf_target(rng=rng)

        if wolf_victim is not None:
            saved_by_bg = wolf_victim == self.bodyguard_target
            saved_by_witch = False
            if not saved_by_bg and self.witch_healed_tonight and self.witch_heal_available:
                saved_by_witch = True
                self.witch_heal_available = False
            if not saved_by_bg and not saved_by_witch:
                self.players[wolf_victim].alive = False
                deaths.append((wolf_victim, "bị Ma Sói cắn"))

        if self.witch_poison_target is not None and self.witch_poison_available:
            self.witch_poison_available = False
            pt = self.witch_poison_target
            if pt in self.players and self.players[pt].alive:
                self.players[pt].alive = False
                deaths.append((pt, "trúng độc của Phù Thủy"))

        self.last_bodyguard_target = self.bodyguard_target

        # Kiểm tra xem Thợ Săn có chết đêm nay không
        self.pending_hunter_id = None
        for uid, _ in deaths:
            if self.players[uid].role == ROLE_HUNTER:
                self.pending_hunter_id = uid
                self.hunter_shot_target = None
                self.hunter_done = False
                break

        return deaths

    # ── Thợ Săn nổ súng ───────────────────────────────────────────────────────

    def begin_hunter_shot(self) -> None:
        self.phase = "HUNTER_SHOT"
        self.hunter_shot_target = None
        self.hunter_done = False
        self.phase_event.clear()

    def submit_hunter_shot(self, hunter_id: int, target_id: Optional[int]) -> tuple[bool, str]:
        if self.phase != "HUNTER_SHOT":
            return False, "Hiện không phải lượt bắn của Thợ Săn."
        if hunter_id != self.pending_hunter_id:
            return False, "Chỉ Thợ Săn vừa bị loại mới được nổ súng."
        if target_id is None:
            self.hunter_shot_target = None
            self.hunter_done = True
            self.phase_event.set()
            return True, "🏹 Bạn đã chọn **không bắn** ai."
        target = self.players.get(target_id)
        if not target or not target.alive or target_id == hunter_id:
            return False, "Mục tiêu bắn không hợp lệ."
        self.hunter_shot_target = target_id
        self.hunter_done = True
        self.phase_event.set()
        return True, f"🏹 Bạn đã nhắm bắn **{target.display_name}**!"

    def resolve_hunter_shot(self) -> Optional[int]:
        target_id = self.hunter_shot_target
        self.pending_hunter_id = None
        self.hunter_shot_target = None
        if target_id is not None and target_id in self.players and self.players[target_id].alive:
            self.players[target_id].alive = False
            return target_id
        return None

    # ── Ban Ngày: Thảo luận & Bỏ phiếu ───────────────────────────────────────

    def begin_day_discuss(self) -> None:
        self.phase = "DAY_DISCUSS"
        self.skip_discuss_votes.clear()
        self.phase_event.clear()

    def vote_skip_discuss(self, user_id: int) -> tuple[bool, str]:
        if self.phase != "DAY_DISCUSS":
            return False, "Hiện không phải pha thảo luận."
        player = self.players.get(user_id)
        if not player or not player.alive:
            return False, "Chỉ người còn sống mới được yêu cầu bỏ phiếu sớm."
        if user_id in self.skip_discuss_votes:
            return False, "Bạn đã bấm chuyển sang bỏ phiếu sớm rồi."
        self.skip_discuss_votes.add(user_id)
        alive_count = len(self.alive_players())
        needed = (alive_count // 2) + 1
        if len(self.skip_discuss_votes) >= needed:
            self.phase_event.set()
            return True, f"⏭️ Đủ phiếu ({len(self.skip_discuss_votes)}/{needed}) — chuyển sang pha bỏ phiếu!"
        return True, f"⏭️ Đã ghi nhận yêu cầu bỏ phiếu sớm ({len(self.skip_discuss_votes)}/{needed})."

    def begin_day_vote(self) -> None:
        self.phase = "DAY_VOTE"
        self.day_votes.clear()
        self.phase_event.clear()

    def submit_day_vote(self, voter_id: int, target_id: Optional[int]) -> tuple[bool, str]:
        if self.phase != "DAY_VOTE":
            return False, "Hiện không phải pha bỏ phiếu treo cổ."
        voter = self.players.get(voter_id)
        if not voter or not voter.alive:
            return False, "Chỉ người còn sống mới được bỏ phiếu."
        if target_id is not None:
            target = self.players.get(target_id)
            if not target or not target.alive:
                return False, "Mục tiêu bỏ phiếu không hợp lệ hoặc đã chết."
            if target_id == voter_id:
                return False, "Không thể tự bỏ phiếu treo cổ chính mình."
        self.day_votes[voter_id] = target_id
        if self.is_vote_ready():
            self.phase_event.set()
        if target_id is None:
            return True, "⚖️ Bạn đã chọn **bỏ phiếu trắng**."
        return True, f"⚖️ Bạn đã bỏ phiếu treo cổ **{self.format_name(target_id)}**."

    def is_vote_ready(self) -> bool:
        if self.phase != "DAY_VOTE":
            return False
        return all(p.user_id in self.day_votes for p in self.alive_players())

    def resolve_day_vote(self) -> tuple[Optional[int], dict[int, int]]:
        """Tính kết quả bỏ phiếu. Hòa phiếu cao nhất → không treo cổ ai."""
        tally: Counter[int] = Counter()
        for voter_id, target_id in self.day_votes.items():
            if voter_id in self.players and self.players[voter_id].alive and target_id is not None:
                if target_id in self.players and self.players[target_id].alive:
                    tally[target_id] += 1

        if not tally:
            return None, {}

        max_votes = max(tally.values())
        top_candidates = [uid for uid, cnt in tally.items() if cnt == max_votes]
        if len(top_candidates) != 1:
            return None, dict(tally)

        executed_id = top_candidates[0]
        self.players[executed_id].alive = False
        if self.players[executed_id].role == ROLE_HUNTER:
            self.pending_hunter_id = executed_id
            self.hunter_shot_target = None
            self.hunter_done = False
        return executed_id, dict(tally)

    # ── Kiểm tra điều kiện thắng ──────────────────────────────────────────────

    def check_winner(self) -> Optional[str]:
        if self.cancelled:
            self.winner = "cancelled"
            self.phase = "ENDED"
            return self.winner
        wolves = len(self.alive_wolves())
        total_alive = len(self.alive_players())
        villagers = total_alive - wolves
        if wolves == 0:
            self.winner = TEAM_VILLAGERS
            self.phase = "ENDED"
            return self.winner
        if wolves >= villagers:
            self.winner = TEAM_WOLVES
            self.phase = "ENDED"
            return self.winner
        return None


# ==============================================================================
# EMBED HELPERS
# ==============================================================================

def build_lobby_embed(game: WerewolfGame) -> discord.Embed:
    embed = discord.Embed(
        title="🐺 Sảnh Chờ — Ma Sói (Werewolf)",
        description=(
            f"Chủ phòng: <@{game.host_id}>\n"
            f"Số người chơi: **{len(game.players)}/{MAX_PLAYERS}** (tối thiểu **{MIN_PLAYERS}**)\n\n"
            "Bấm **✅ Tham gia** bên dưới. Khi đủ người, chủ phòng bấm **🚀 Bắt đầu**.\n"
            "*Mọi thao tác xem vai & kỹ năng ban đêm đều dùng tin nhắn bí mật (Ephemeral), không cần mở DM.*"
        ),
        color=0x5865F2,
    )
    if game.players:
        names = "\n".join(
            f"{idx}. {p.display_name}" + (" 👑" if p.user_id == game.host_id else "")
            for idx, p in enumerate(game.players.values(), 1)
        )
    else:
        names = "_Chưa có ai tham gia..._"
    embed.add_field(name="Danh sách người chơi", value=names, inline=False)
    return embed


def build_status_embed(game: WerewolfGame, title: str, description: str, color: int) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, color=color)
    alive_list = [p.display_name for p in game.players.values() if p.alive]
    dead_list = [f"~~{p.display_name}~~" for p in game.players.values() if not p.alive]
    embed.add_field(
        name=f"💚 Còn sống ({len(alive_list)})",
        value=", ".join(alive_list) if alive_list else "Không còn ai",
        inline=False,
    )
    if dead_list:
        embed.add_field(
            name=f"💀 Đã bị loại ({len(dead_list)})",
            value=", ".join(dead_list),
            inline=False,
        )
    embed.set_footer(text=f"Đêm/Ngày thứ {game.day_number} • Bấm '🃏 Xem vai trò' bất cứ lúc nào")
    return embed


def build_end_embed(game: WerewolfGame) -> discord.Embed:
    if game.winner == TEAM_VILLAGERS:
        title = "🏆 PHE DÂN LÀNG CHIẾN THẮNG!"
        desc = "Toàn bộ Ma Sói đã bị tiêu diệt. Ngôi làng trở lại bình yên!"
        color = 0x2ECC71
    elif game.winner == TEAM_WOLVES:
        title = "🐺 PHE MA SÓI CHIẾN THẮNG!"
        desc = "Ma Sói đã áp đảo ngôi làng trong màn đêm!"
        color = 0xE74C3C
    else:
        title = "🛑 Ván Ma Sói Đã Kết Thúc"
        desc = "Ván chơi đã bị hủy."
        color = 0x95A5A6

    embed = discord.Embed(title=title, description=desc, color=color)
    rows = []
    for p in game.players.values():
        role_label = ROLE_INFO[p.role]["name"]
        status = "💚 Sống" if p.alive else "💀 Chết"
        rows.append(f"• **{p.display_name}** — {role_label} ({status})")
    if rows:
        embed.add_field(name="🎭 Bảng lộ diện vai trò", value="\n".join(rows), inline=False)
    return embed


def build_rules_embed() -> discord.Embed:
    embed = discord.Embed(
        title="📖 Luật Chơi Ma Sói (Werewolf) — TNC",
        description=(
            "Chơi từ **5 đến 16 người** ngay trong Thread Discord.\n"
            "• **Ban Đêm**: Các vai đặc biệt bấm nút **🌙 Hành động đêm** để dùng kỹ năng bí mật.\n"
            "• **Ban Ngày**: Mọi người thảo luận và bấm **⚖️ Bỏ phiếu treo cổ** để loại kẻ tình nghi.\n"
            "• **Thắng cuộc**: Dân làng thắng khi diệt hết Sói; Ma Sói thắng khi số Sói ≥ số Dân còn sống."
        ),
        color=0x3498DB,
    )
    for role_key in (ROLE_WEREWOLF, ROLE_SEER, ROLE_BODYGUARD, ROLE_WITCH, ROLE_HUNTER, ROLE_VILLAGER):
        info = ROLE_INFO[role_key]
        embed.add_field(name=info["name"], value=info["desc"], inline=False)
    embed.set_footer(text="Dùng /masoi tao để mở sảnh • /masoi dung để hủy ván")
    return embed


# ==============================================================================
# DISCORD UI VIEWS
# ==============================================================================

class LobbyView(discord.ui.View):
    def __init__(self, cog: WerewolfCog, game: WerewolfGame):
        super().__init__(timeout=LOBBY_TIMEOUT + 30)
        self.cog = cog
        self.game = game

    @discord.ui.button(label="Tham gia", emoji="✅", style=discord.ButtonStyle.success)
    async def join_btn(self, interaction: discord.Interaction, _button: discord.ui.Button):
        async with self.game.lock:
            other = self.cog.find_player_game(interaction.user.id)
            if other is not None and other is not self.game:
                await interaction.response.send_message(
                    "❌ Bạn đang tham gia một ván Ma Sói khác.", ephemeral=True
                )
                return
            ok, msg = self.game.add_player(interaction.user.id, interaction.user.display_name)
            if not ok:
                await interaction.response.send_message(f"⚠️ {msg}", ephemeral=True)
                return
            embed = build_lobby_embed(self.game)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Rời phòng", emoji="🚪", style=discord.ButtonStyle.secondary)
    async def leave_btn(self, interaction: discord.Interaction, _button: discord.ui.Button):
        async with self.game.lock:
            ok, msg = self.game.remove_player(interaction.user.id)
            if not ok:
                await interaction.response.send_message(f"⚠️ {msg}", ephemeral=True)
                return
            embed = build_lobby_embed(self.game)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Bắt đầu", emoji="🚀", style=discord.ButtonStyle.primary)
    async def start_btn(self, interaction: discord.Interaction, _button: discord.ui.Button):
        async with self.game.lock:
            if interaction.user.id != self.game.host_id and not is_officer(interaction.user):
                await interaction.response.send_message(
                    "❌ Chỉ chủ phòng hoặc Officer mới được bắt đầu ván.", ephemeral=True
                )
                return
            ok, msg = self.game.start()
            if not ok:
                await interaction.response.send_message(f"⚠️ {msg}", ephemeral=True)
                return
        self.stop()
        await interaction.response.edit_message(
            embed=discord.Embed(
                title="🐺 Ván Ma Sói Đã Bắt Đầu!",
                description=f"Đã chia vai bí mật cho **{len(self.game.players)}** người chơi. Hãy bấm **🃏 Xem vai trò** ở bảng bên dưới!",
                color=0x2ECC71,
            ),
            view=None,
        )

    @discord.ui.button(label="Hủy phòng", emoji="❌", style=discord.ButtonStyle.danger)
    async def cancel_btn(self, interaction: discord.Interaction, _button: discord.ui.Button):
        async with self.game.lock:
            if interaction.user.id != self.game.host_id and not is_officer(interaction.user):
                await interaction.response.send_message(
                    "❌ Chỉ chủ phòng hoặc Officer mới được hủy phòng.", ephemeral=True
                )
                return
            self.game.cancelled = True
            self.game.winner = "cancelled"
            self.game.phase = "ENDED"
            self.game.start_event.set()
        self.stop()
        await interaction.response.edit_message(
            embed=discord.Embed(title="🛑 Sảnh Ma Sói Đã Bị Hủy", color=0x95A5A6),
            view=None,
        )


class TargetSelectView(discord.ui.View):
    """Dropdown Ephemeral dùng chung cho chọn mục tiêu đêm / vote ngày / Thợ Săn bắn."""

    def __init__(
        self,
        game: WerewolfGame,
        options: list[discord.SelectOption],
        placeholder: str,
        handler,
    ):
        super().__init__(timeout=60)
        self.game = game
        self.handler = handler
        select = discord.ui.Select(placeholder=placeholder, options=options[:25])
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction):
        raw_value = interaction.data["values"][0]
        target_id = None if raw_value == "skip" else int(raw_value)
        async with self.game.lock:
            ok, msg = self.handler(interaction.user.id, target_id)
        prefix = "" if ok else "⚠️ "
        await interaction.response.edit_message(content=f"{prefix}{msg}", view=None)
        self.stop()


class WitchActionView(discord.ui.View):
    """Bảng Ephemeral riêng cho Phù Thủy chọn Cứu / Độc / Xong lượt."""

    def __init__(self, game: WerewolfGame, witch_id: int):
        super().__init__(timeout=60)
        self.game = game
        self.witch_id = witch_id

        heal_btn = discord.ui.Button(
            label="Dùng Bình Cứu",
            emoji="💚",
            style=discord.ButtonStyle.success,
            disabled=not (game.witch_heal_available and not game.witch_healed_tonight),
        )
        heal_btn.callback = self._on_heal
        self.add_item(heal_btn)

        if game.witch_poison_available and game.witch_poison_target is None:
            opts = [
                discord.SelectOption(label=p.display_name[:100], value=str(p.user_id))
                for p in game.alive_players()
                if p.user_id != witch_id
            ]
            if opts:
                poison_select = discord.ui.Select(
                    placeholder="☠️ Chọn người để đầu độc (tùy chọn)...",
                    options=opts[:25],
                )
                poison_select.callback = self._on_poison
                self.add_item(poison_select)

        skip_btn = discord.ui.Button(
            label="Xong lượt / Không dùng",
            emoji="⏭️",
            style=discord.ButtonStyle.secondary,
        )
        skip_btn.callback = self._on_skip
        self.add_item(skip_btn)

    async def _on_heal(self, interaction: discord.Interaction):
        async with self.game.lock:
            ok, msg = self.game.submit_witch(self.witch_id, heal=True)
        await interaction.response.edit_message(content=msg if ok else f"⚠️ {msg}", view=None)
        self.stop()

    async def _on_poison(self, interaction: discord.Interaction):
        target_id = int(interaction.data["values"][0])
        async with self.game.lock:
            ok, msg = self.game.submit_witch(self.witch_id, poison_target=target_id)
        await interaction.response.edit_message(content=msg if ok else f"⚠️ {msg}", view=None)
        self.stop()

    async def _on_skip(self, interaction: discord.Interaction):
        async with self.game.lock:
            ok, msg = self.game.submit_witch(self.witch_id, skip=True)
        await interaction.response.edit_message(content=msg if ok else f"⚠️ {msg}", view=None)
        self.stop()


class GameControlView(discord.ui.View):
    """Bảng nút điều khiển chính gắn trên tin nhắn mỗi pha."""

    def __init__(self, game: WerewolfGame, phase: str):
        super().__init__(timeout=300)
        self.game = game

        role_btn = discord.ui.Button(label="Xem vai trò", emoji="🃏", style=discord.ButtonStyle.secondary)
        role_btn.callback = self._on_view_role
        self.add_item(role_btn)

        if phase == "NIGHT":
            night_btn = discord.ui.Button(label="Hành động đêm", emoji="🌙", style=discord.ButtonStyle.primary)
            night_btn.callback = self._on_night_action
            self.add_item(night_btn)
        elif phase == "DAY_DISCUSS":
            skip_btn = discord.ui.Button(label="Bỏ phiếu sớm", emoji="⏭️", style=discord.ButtonStyle.primary)
            skip_btn.callback = self._on_skip_discuss
            self.add_item(skip_btn)
        elif phase == "DAY_VOTE":
            vote_btn = discord.ui.Button(label="Bỏ phiếu treo cổ", emoji="⚖️", style=discord.ButtonStyle.danger)
            vote_btn.callback = self._on_day_vote
            self.add_item(vote_btn)
        elif phase == "HUNTER_SHOT":
            shot_btn = discord.ui.Button(label="Thợ Săn nổ súng", emoji="🏹", style=discord.ButtonStyle.danger)
            shot_btn.callback = self._on_hunter_shot
            self.add_item(shot_btn)

    async def _on_view_role(self, interaction: discord.Interaction):
        player = self.game.players.get(interaction.user.id)
        if not player:
            await interaction.response.send_message("Bạn không tham gia ván này.", ephemeral=True)
            return
        info = ROLE_INFO[player.role]
        lines = [
            f"🎭 Vai trò của bạn: **{info['name']}**",
            f"📌 Trạng thái: {'💚 Còn sống' if player.alive else '💀 Đã bị loại'}",
            f"📖 Kỹ năng: {info['desc']}",
        ]
        if player.is_wolf:
            pack = [
                f"**{p.display_name}** ({'sống' if p.alive else 'chết'})"
                for p in self.game.players.values()
                if p.is_wolf
            ]
            lines.append(f"🐺 Bầy Sói của bạn: {', '.join(pack)}")
            if self.game.phase == "NIGHT" and self.game.wolf_votes:
                votes_txt = ", ".join(
                    f"{self.game.format_name(wid)} → {self.game.format_name(tid)}"
                    for wid, tid in self.game.wolf_votes.items()
                )
                lines.append(f"🎯 Phiếu cắn đêm nay: {votes_txt}")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    async def _on_night_action(self, interaction: discord.Interaction):
        async with self.game.lock:
            if self.game.phase != "NIGHT":
                await interaction.response.send_message("⚠️ Ban đêm đã kết thúc.", ephemeral=True)
                return
            player = self.game.players.get(interaction.user.id)
            if not player:
                await interaction.response.send_message("Bạn không tham gia ván này.", ephemeral=True)
                return
            if not player.alive:
                await interaction.response.send_message("💀 Bạn đã bị loại, không thể hành động.", ephemeral=True)
                return

            if player.role == ROLE_WEREWOLF:
                opts = [
                    discord.SelectOption(label=p.display_name[:100], value=str(p.user_id))
                    for p in self.game.alive_players()
                    if not p.is_wolf
                ]
                pack_votes = ""
                if self.game.wolf_votes:
                    pack_votes = "\n🎯 Đồng bọn đang chọn: " + ", ".join(
                        f"{self.game.format_name(wid)} → {self.game.format_name(tid)}"
                        for wid, tid in self.game.wolf_votes.items()
                    )
                view = TargetSelectView(self.game, opts, "Chọn nạn nhân để cắn...", self.game.submit_wolf_vote)
                await interaction.response.send_message(
                    f"🐺 **Lượt Ma Sói** — Chọn 1 người để cắn đêm nay:{pack_votes}",
                    view=view,
                    ephemeral=True,
                )
                return

            if player.role == ROLE_BODYGUARD:
                opts = [
                    discord.SelectOption(label=p.display_name[:100], value=str(p.user_id))
                    for p in self.game.alive_players()
                    if p.user_id != self.game.last_bodyguard_target
                ]
                view = TargetSelectView(self.game, opts, "Chọn người để bảo vệ...", self.game.submit_bodyguard)
                await interaction.response.send_message(
                    "🛡️ **Lượt Bảo Vệ** — Chọn 1 người bảo vệ đêm nay (không trùng đêm trước):",
                    view=view,
                    ephemeral=True,
                )
                return

            if player.role == ROLE_SEER:
                if self.game.seer_checked:
                    await interaction.response.send_message("🔮 Đêm nay bạn đã soi rồi.", ephemeral=True)
                    return
                opts = [
                    discord.SelectOption(label=p.display_name[:100], value=str(p.user_id))
                    for p in self.game.alive_players()
                    if p.user_id != player.user_id
                ]
                view = TargetSelectView(self.game, opts, "Chọn người để soi...", self.game.submit_seer)
                await interaction.response.send_message(
                    "🔮 **Lượt Tiên Tri** — Chọn 1 người để kiểm tra danh tính:",
                    view=view,
                    ephemeral=True,
                )
                return

            if player.role == ROLE_WITCH:
                if not self.game.witch_heal_available and not self.game.witch_poison_available:
                    await interaction.response.send_message("🧪 Bạn đã dùng hết cả 2 bình thuốc.", ephemeral=True)
                    return
                victim = self.game.get_preview_wolf_victim()
                if self.game.witch_heal_available and victim is not None:
                    victim_line = f"🩸 Nạn nhân đang bị Sói nhắm cắn đêm nay: **{self.game.format_name(victim)}**"
                elif self.game.witch_heal_available:
                    victim_line = "ℹ️ Sói chưa chốt mục tiêu (hoặc mục tiêu đã được Bảo Vệ). Bạn có thể chờ vài giây rồi bấm lại, hoặc dùng Bình Độc / Xong lượt."
                else:
                    victim_line = "💚 Bình Cứu: Đã dùng."
                view = WitchActionView(self.game, player.user_id)
                await interaction.response.send_message(
                    f"🧪 **Lượt Phù Thủy**\n{victim_line}",
                    view=view,
                    ephemeral=True,
                )
                return

            await interaction.response.send_message(
                f"😴 Vai **{ROLE_INFO[player.role]['name']}** không có kỹ năng ban đêm. Chờ trời sáng nhé!",
                ephemeral=True,
            )

    async def _on_skip_discuss(self, interaction: discord.Interaction):
        async with self.game.lock:
            ok, msg = self.game.vote_skip_discuss(interaction.user.id)
        await interaction.response.send_message(msg if ok else f"⚠️ {msg}", ephemeral=True)

    async def _on_day_vote(self, interaction: discord.Interaction):
        async with self.game.lock:
            if self.game.phase != "DAY_VOTE":
                await interaction.response.send_message("⚠️ Pha bỏ phiếu đã kết thúc.", ephemeral=True)
                return
            player = self.game.players.get(interaction.user.id)
            if not player or not player.alive:
                await interaction.response.send_message("⚠️ Chỉ người còn sống mới được bỏ phiếu.", ephemeral=True)
                return
            opts = [
                discord.SelectOption(label=p.display_name[:100], value=str(p.user_id))
                for p in self.game.alive_players()
                if p.user_id != player.user_id
            ]
            opts.append(discord.SelectOption(label="🏳️ Bỏ phiếu trắng (không treo ai)", value="skip"))
            view = TargetSelectView(self.game, opts, "Chọn người muốn treo cổ...", self.game.submit_day_vote)
        await interaction.response.send_message(
            "⚖️ Chọn người bạn nghi là Ma Sói để treo cổ:", view=view, ephemeral=True
        )

    async def _on_hunter_shot(self, interaction: discord.Interaction):
        async with self.game.lock:
            if self.game.phase != "HUNTER_SHOT" or interaction.user.id != self.game.pending_hunter_id:
                await interaction.response.send_message("❌ Chỉ Thợ Săn vừa bị loại mới được bấm nút này.", ephemeral=True)
                return
            opts = [
                discord.SelectOption(label=p.display_name[:100], value=str(p.user_id))
                for p in self.game.alive_players()
                if p.user_id != interaction.user.id
            ]
            opts.append(discord.SelectOption(label="🏳️ Không bắn ai", value="skip"))
            view = TargetSelectView(self.game, opts, "Chọn mục tiêu bắn kéo theo...", self.game.submit_hunter_shot)
        await interaction.response.send_message(
            "🏹 **Phát bắn cuối cùng của Thợ Săn** — Chọn 1 người kéo theo:", view=view, ephemeral=True
        )


# ==============================================================================
# COG CHÍNH
# ==============================================================================

class WerewolfCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # channel_id -> WerewolfGame
        self.active_games: dict[int, WerewolfGame] = {}

    def find_player_game(self, user_id: int) -> Optional[WerewolfGame]:
        for game in self.active_games.values():
            if game.phase != "ENDED" and user_id in game.players:
                return game
        return None

    def guild_game_count(self, guild_id: int) -> int:
        return sum(1 for g in self.active_games.values() if g.guild_id == guild_id and g.phase != "ENDED")

    async def cog_unload(self) -> None:
        for game in list(self.active_games.values()):
            game.cancelled = True
            if game.task and not game.task.done():
                game.task.cancel()
        self.active_games.clear()

    async def _wait_phase(self, game: WerewolfGame, timeout: float) -> None:
        try:
            await asyncio.wait_for(game.phase_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass

    async def _handle_hunter_phase(self, channel: discord.abc.Messageable, game: WerewolfGame) -> None:
        if game.pending_hunter_id is None:
            return
        hunter_id = game.pending_hunter_id
        game.begin_hunter_shot()
        view = GameControlView(game, "HUNTER_SHOT")
        await channel.send(
            embed=build_status_embed(
                game,
                "🏹 Thợ Săn Nổ Súng!",
                f"**{game.format_name(hunter_id)}** là **🏹 Thợ Săn**! Bạn có **{HUNTER_DURATION}s** để bấm nút chọn bắn kéo theo 1 người.",
                0xE67E22,
            ),
            view=view,
        )
        await self._wait_phase(game, HUNTER_DURATION)
        view.stop()
        if game.cancelled:
            return
        async with game.lock:
            shot_id = game.resolve_hunter_shot()
        if shot_id is not None:
            await channel.send(
                f"💥 **ĐOÀNG!** Thợ Săn **{game.format_name(hunter_id)}** đã bắn hạ **{game.format_name(shot_id)}** trước khi gục ngã!"
            )
        else:
            await channel.send(f"🏹 Thợ Săn **{game.format_name(hunter_id)}** đã chọn không bắn ai.")

    async def _run_game_loop(self, channel: discord.abc.Messageable, game: WerewolfGame) -> None:
        try:
            # 1. Chờ chủ phòng bấm Bắt đầu (hoặc tự hủy sau LOBBY_TIMEOUT)
            try:
                await asyncio.wait_for(game.start_event.wait(), timeout=LOBBY_TIMEOUT)
            except asyncio.TimeoutError:
                game.cancelled = True
                game.phase = "ENDED"
                await channel.send("⌛ Sảnh chờ Ma Sói đã hết thời gian chờ (10 phút) và tự động đóng.")
                return

            if game.cancelled or game.phase == "ENDED":
                return

            # 2. Vòng lặp Đêm → Bình minh → Thảo luận → Bỏ phiếu
            while not game.cancelled and game.phase != "ENDED":
                # --- BAN ĐÊM ---
                night_view = GameControlView(game, "NIGHT")
                await channel.send(
                    embed=build_status_embed(
                        game,
                        f"🌙 Đêm Thứ {game.day_number} Buông Xuống",
                        (
                            f"Mọi người hãy nhắm mắt... (**{NIGHT_DURATION}s**, tự chuyển sớm khi tất cả đã hành động).\n"
                            "• Bấm **🃏 Xem vai trò** để biết vai của mình.\n"
                            "• Vai đặc biệt bấm **🌙 Hành động đêm** để dùng kỹ năng bí mật."
                        ),
                        0x2C3E50,
                    ),
                    view=night_view,
                )
                await self._wait_phase(game, NIGHT_DURATION)
                night_view.stop()
                if game.cancelled:
                    return

                # --- BÌNH MINH ---
                async with game.lock:
                    deaths = game.resolve_night()
                if deaths:
                    death_lines = "\n".join(
                        f"💀 **{game.format_name(uid)}** đã chết ({reason})."
                        for uid, reason in deaths
                    )
                else:
                    death_lines = "☀️ Một đêm bình yên — **không có ai thiệt mạng!**"

                await channel.send(
                    embed=build_status_embed(
                        game, f"🌅 Bình Minh Ngày Thứ {game.day_number}", death_lines, 0xF1C40F
                    )
                )

                # Nếu Thợ Săn chết ban đêm → cho bắn trước khi xét thắng
                if game.pending_hunter_id is not None:
                    await self._handle_hunter_phase(channel, game)
                    if game.cancelled:
                        return

                async with game.lock:
                    if game.check_winner():
                        break

                # --- THẢO LUẬN BAN NGÀY ---
                async with game.lock:
                    game.begin_day_discuss()
                discuss_view = GameControlView(game, "DAY_DISCUSS")
                await channel.send(
                    embed=build_status_embed(
                        game,
                        f"🗣️ Thảo Luận Ngày Thứ {game.day_number}",
                        (
                            f"Dân làng có **{DISCUSS_DURATION}s** để tranh luận tìm ra Ma Sói.\n"
                            "Bấm **⏭️ Bỏ phiếu sớm** nếu muốn chuyển thẳng sang phần treo cổ (cần quá bán người sống)."
                        ),
                        0x3498DB,
                    ),
                    view=discuss_view,
                )
                await self._wait_phase(game, DISCUSS_DURATION)
                discuss_view.stop()
                if game.cancelled:
                    return

                # --- BỎ PHIẾU TREO CỔ ---
                async with game.lock:
                    game.begin_day_vote()
                vote_view = GameControlView(game, "DAY_VOTE")
                await channel.send(
                    embed=build_status_embed(
                        game,
                        f"⚖️ Bỏ Phiếu Treo Cổ — Ngày Thứ {game.day_number}",
                        f"Bấm **⚖️ Bỏ phiếu treo cổ** bên dưới trong **{VOTE_DURATION}s** (hòa phiếu = không treo ai).",
                        0xE74C3C,
                    ),
                    view=vote_view,
                )
                await self._wait_phase(game, VOTE_DURATION)
                vote_view.stop()
                if game.cancelled:
                    return

                async with game.lock:
                    executed_id, tally = game.resolve_day_vote()

                tally_lines = [
                    f"• **{game.format_name(uid)}**: {cnt} phiếu"
                    for uid, cnt in sorted(tally.items(), key=lambda item: (-item[1], item[0]))
                ]
                tally_text = "\n".join(tally_lines) if tally_lines else "_Không có phiếu treo cổ nào._"
                if executed_id is not None:
                    verdict_text = f"🪢 Dân làng đã treo cổ **{game.format_name(executed_id)}**!\n\n{tally_text}"
                else:
                    verdict_text = f"🤝 Hòa phiếu hoặc không đủ phiếu — **hôm nay không ai bị treo cổ.**\n\n{tally_text}"

                await channel.send(
                    embed=build_status_embed(
                        game, f"📜 Kết Quả Bỏ Phiếu Ngày Thứ {game.day_number}", verdict_text, 0x9B59B6
                    )
                )

                # Nếu Thợ Săn bị treo cổ → cho bắn kéo theo
                if game.pending_hunter_id is not None:
                    await self._handle_hunter_phase(channel, game)
                    if game.cancelled:
                        return

                async with game.lock:
                    if game.check_winner():
                        break
                    game.begin_night()

            # 3. Công bố kết thúc ván
            if not game.cancelled:
                await channel.send(embed=build_end_embed(game))
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            print(f"❌ [Werewolf] Lỗi trong game loop (channel={game.channel_id}): {exc}")
            try:
                await channel.send("⚠️ Ván Ma Sói gặp lỗi bất ngờ và đã tự động dừng.")
            except Exception:
                pass
        finally:
            self.active_games.pop(game.channel_id, None)

    # ── Slash Commands: /masoi ────────────────────────────────────────────────

    masoi_group = app_commands.Group(name="masoi", description="Game Ma Sói (Werewolf) cho Guild")

    @masoi_group.command(name="tao", description="Mở sảnh chơi Ma Sói mới (5–16 người)")
    async def masoi_create(self, interaction: discord.Interaction):
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("❌ Lệnh này chỉ dùng trong server Discord.", ephemeral=True)
            return

        if self.find_player_game(interaction.user.id) is not None:
            await interaction.response.send_message("❌ Bạn đang ở trong một ván Ma Sói khác.", ephemeral=True)
            return

        if self.guild_game_count(interaction.guild.id) >= MAX_GAMES_PER_GUILD:
            await interaction.response.send_message(
                f"⚠️ Server đang có tối đa {MAX_GAMES_PER_GUILD} ván Ma Sói chạy song song. Hãy chờ ván hiện tại kết thúc!",
                ephemeral=True,
            )
            return

        await interaction.response.defer()

        target_channel: discord.abc.Messageable = interaction.channel
        created_thread = False
        if isinstance(interaction.channel, discord.TextChannel):
            try:
                thread = await interaction.channel.create_thread(
                    name=f"🐺 Ma Sói — {interaction.user.display_name}"[:95],
                    type=discord.ChannelType.public_thread,
                    auto_archive_duration=60,
                )
                target_channel = thread
                created_thread = True
            except Exception:
                # Fallback chạy trực tiếp ở kênh nếu thiếu quyền tạo thread
                target_channel = interaction.channel

        channel_id = getattr(target_channel, "id", interaction.channel.id)
        if channel_id in self.active_games:
            await interaction.followup.send("⚠️ Kênh này đã có một ván Ma Sói đang chạy.", ephemeral=True)
            return

        game = WerewolfGame(
            guild_id=interaction.guild.id,
            channel_id=channel_id,
            host_id=interaction.user.id,
        )
        game.add_player(interaction.user.id, interaction.user.display_name)
        self.active_games[channel_id] = game

        lobby_view = LobbyView(self, game)
        msg = await target_channel.send(embed=build_lobby_embed(game), view=lobby_view)
        game.control_message_id = msg.id
        game.task = asyncio.create_task(self._run_game_loop(target_channel, game))

        if created_thread:
            await interaction.followup.send(f"🐺 Đã mở sảnh Ma Sói tại {target_channel.mention}! Bấm vào để tham gia.")
        else:
            await interaction.followup.send("🐺 Đã mở sảnh Ma Sói ngay bên dưới!", ephemeral=True)

    @masoi_group.command(name="luatchoi", description="Xem luật chơi và danh sách vai trò Ma Sói")
    async def masoi_rules(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=build_rules_embed(), ephemeral=True)

    @masoi_group.command(name="dung", description="Dừng ván Ma Sói đang chạy ở kênh/thread này (Chủ phòng / Officer)")
    async def masoi_stop(self, interaction: discord.Interaction):
        if interaction.channel is None:
            await interaction.response.send_message("❌ Không xác định được kênh.", ephemeral=True)
            return
        game = self.active_games.get(interaction.channel.id)
        if game is None:
            await interaction.response.send_message("⚠️ Không có ván Ma Sói nào đang chạy ở kênh/thread này.", ephemeral=True)
            return
        if interaction.user.id != game.host_id and not is_officer(interaction.user):
            await interaction.response.send_message(
                "❌ Chỉ chủ phòng hoặc Officer mới được dừng ván chơi.", ephemeral=True
            )
            return

        game.cancelled = True
        game.winner = "cancelled"
        game.phase = "ENDED"
        game.start_event.set()
        game.phase_event.set()
        if game.task and not game.task.done():
            game.task.cancel()
        self.active_games.pop(interaction.channel.id, None)
        await interaction.response.send_message("🛑 Đã dừng ván Ma Sói hiện tại và dọn dẹp phòng.")


async def setup(bot: commands.Bot):
    await bot.add_cog(WerewolfCog(bot))
