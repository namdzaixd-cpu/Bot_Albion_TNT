"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DiscordSDK, patchUrlMappings } from "@discord/embedded-app-sdk";
import {
  Clock,
  Crown,
  Flame,
  RefreshCw,
  RotateCcw,
  Search,
  Shield,
  Sparkles,
  Swords,
  UserCheck,
  Users,
} from "lucide-react";
import type { LabWarRoomSlot } from "@/lib/wowLabDefaults";

interface ActivityUser {
  discordId: string;
  username: string;
  avatar: string | null;
  isOfficer: boolean;
}

interface HubPayload {
  user: ActivityUser;
  profile: {
    ign: string;
    playerId: string;
    region: string;
    registeredAt: string | null;
  } | null;
  siphoned: {
    lastUpdate: string;
    totalMembers: number;
    totalPoints: number;
    myRank: number | null;
    myPoints: number;
    leaderboard: Array<{ rank: number; name: string; points: number }>;
  };
  guildStats: {
    verifiedMembers: number;
  };
}

interface WarRoomPayload {
  user?: ActivityUser;
  warRoom: {
    title: string;
    updated_at: string;
    slots: LabWarRoomSlot[];
  };
}

const ROLE_STYLES: Record<
  LabWarRoomSlot["role"],
  { pill: string; border: string; label: string }
> = {
  TANK: {
    pill: "bg-blue-500/20 text-blue-300 border-blue-400/40",
    border: "border-blue-400/50",
    label: "Tank",
  },
  HEAL: {
    pill: "bg-emerald-500/20 text-emerald-300 border-emerald-400/40",
    border: "border-emerald-400/50",
    label: "Heal",
  },
  SUPPORT: {
    pill: "bg-purple-500/20 text-purple-300 border-purple-400/40",
    border: "border-purple-400/50",
    label: "Support",
  },
  DPS: {
    pill: "bg-rose-500/20 text-rose-300 border-rose-400/40",
    border: "border-rose-400/50",
    label: "DPS",
  },
};

function computeUtcAndMaintenance(now: Date) {
  const hh = String(now.getUTCHours()).padStart(2, "0");
  const mm = String(now.getUTCMinutes()).padStart(2, "0");
  const ss = String(now.getUTCSeconds()).padStart(2, "0");

  // Bảo trì Albion Asia diễn ra lúc 23:00 UTC hằng ngày
  const nextMaint = new Date(
    Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), 23, 0, 0)
  );
  if (now >= nextMaint) {
    nextMaint.setUTCDate(nextMaint.getUTCDate() + 1);
  }
  const diffSec = Math.max(0, Math.floor((nextMaint.getTime() - now.getTime()) / 1000));
  const remH = Math.floor(diffSec / 3600);
  const remM = Math.floor((diffSec % 3600) / 60);

  return {
    utcTime: `${hh}:${mm}:${ss} UTC`,
    maintCountdown: `${remH}h ${String(remM).padStart(2, "0")}m`,
  };
}

export default function TncActivityPage() {
  const [activeTab, setActiveTab] = useState<"war-room" | "live-hub">("war-room");
  const [modeLabel, setModeLabel] = useState<"Discord Live" | "Web Preview" | "Connecting">(
    "Connecting"
  );
  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const [user, setUser] = useState<ActivityUser | null>(null);
  const [hub, setHub] = useState<HubPayload | null>(null);
  const [warRoom, setWarRoom] = useState<WarRoomPayload["warRoom"] | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [busySlotId, setBusySlotId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [thermalThrottle, setThermalThrottle] = useState(false);
  const [clock, setClock] = useState(() => computeUtcAndMaintenance(new Date()));

  const tokenRef = useRef<string | null>(null);
  tokenRef.current = sessionToken;

  const authHeaders = useCallback((): HeadersInit => {
    const h: Record<string, string> = { "Content-Type": "application/json" };
    if (tokenRef.current) {
      h.Authorization = `Bearer ${tokenRef.current}`;
    }
    return h;
  }, []);

  const fetchWarRoom = useCallback(async () => {
    const res = await fetch("/api/activity/war-room", {
      headers: authHeaders(),
      cache: "no-store",
    });
    if (!res.ok) {
      const err = (await res.json().catch(() => ({}))) as { error?: string };
      throw new Error(err.error || `Lỗi tải War Room (${res.status})`);
    }
    const data = (await res.json()) as WarRoomPayload;
    setWarRoom(data.warRoom);
    if (data.user) setUser(data.user);
  }, [authHeaders]);

  const fetchHub = useCallback(async () => {
    const res = await fetch("/api/activity/hub", {
      headers: authHeaders(),
      cache: "no-store",
    });
    if (!res.ok) {
      const err = (await res.json().catch(() => ({}))) as { error?: string };
      throw new Error(err.error || `Lỗi tải Live Hub (${res.status})`);
    }
    const data = (await res.json()) as HubPayload;
    setHub(data);
    if (data.user) setUser(data.user);
  }, [authHeaders]);

  // Đồng hồ UTC mượt mỗi giây
  useEffect(() => {
    const timer = setInterval(() => {
      setClock(computeUtcAndMaintenance(new Date()));
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  // Khởi tạo Discord Embedded App SDK hoặc fallback Web Preview (NextAuth)
  useEffect(() => {
    let mounted = true;

    async function bootstrap() {
      setLoading(true);
      setErrorMsg(null);
      const params = new URLSearchParams(window.location.search);
      const insideDiscord = params.has("frame_id") && params.has("instance_id");

      try {
        if (insideDiscord) {
          const clientId =
            process.env.NEXT_PUBLIC_LAB_DISCORD_CLIENT_ID ||
            process.env.NEXT_PUBLIC_DISCORD_CLIENT_ID ||
            "";
          if (!clientId) {
            throw new Error(
              "Chưa thiết lập NEXT_PUBLIC_LAB_DISCORD_CLIENT_ID trên Vercel để khởi chạy Discord Activity."
            );
          }

          patchUrlMappings([]);
          const discordSdk = new DiscordSDK(clientId);
          await discordSdk.ready();

          // Theo dõi trạng thái nhiệt Mobile (iOS/Android) để tiết kiệm pin
          try {
            await discordSdk.subscribe("THERMAL_STATE_UPDATE", (ev: { thermal_state: number }) => {
              if (!mounted) return;
              setThermalThrottle(ev.thermal_state >= 2);
            });
          } catch {
            // Desktop không phát sự kiện thermal — bỏ qua an toàn
          }

          const { code } = await discordSdk.commands.authorize({
            client_id: clientId,
            response_type: "code",
            state: "",
            prompt: "none",
            scope: ["identify", "guilds"],
          });

          const tokenRes = await fetch("/api/activity/token", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ code }),
          });
          if (!tokenRes.ok) {
            const detail = (await tokenRes.json().catch(() => ({}))) as { error?: string };
            throw new Error(detail.error || "Xác thực Discord Activity thất bại.");
          }

          const tokenJson = (await tokenRes.json()) as {
            access_token: string;
            session_token: string;
            user: ActivityUser;
          };

          await discordSdk.commands.authenticate({
            access_token: tokenJson.access_token,
          });

          if (!mounted) return;
          tokenRef.current = tokenJson.session_token;
          setSessionToken(tokenJson.session_token);
          setUser(tokenJson.user);
          setModeLabel("Discord Live");
        } else {
          setModeLabel("Web Preview");
        }

        await Promise.all([fetchWarRoom(), fetchHub()]);
      } catch (err) {
        if (!mounted) return;
        const msg = err instanceof Error ? err.message : "Không thể khởi động TNC Mini-App.";
        setErrorMsg(msg);
      } finally {
        if (mounted) setLoading(false);
      }
    }

    bootstrap();
    return () => {
      mounted = false;
    };
  }, [fetchHub, fetchWarRoom]);

  // Đồng bộ War Room nhẹ (3.5s thường, 8s khi máy nóng, dừng hẳn khi ẩn tab)
  useEffect(() => {
    if (loading || errorMsg) return;
    const intervalMs = thermalThrottle ? 8000 : 3500;
    const timer = setInterval(() => {
      if (document.hidden) return;
      if (activeTab === "war-room") {
        fetchWarRoom().catch(() => {});
      }
    }, intervalMs);
    return () => clearInterval(timer);
  }, [activeTab, errorMsg, fetchWarRoom, loading, thermalThrottle]);

  const showNotice = useCallback((text: string) => {
    setNotice(text);
    setTimeout(() => {
      setNotice((prev) => (prev === text ? null : prev));
    }, 2800);
  }, []);

  const handleSlotAction = useCallback(
    async (action: "claim" | "leave" | "reset", slotId?: string) => {
      setBusySlotId(slotId || action);
      try {
        const res = await fetch("/api/activity/war-room", {
          method: "POST",
          headers: authHeaders(),
          body: JSON.stringify({ action, slotId }),
        });
        const data = (await res.json().catch(() => ({}))) as {
          warRoom?: WarRoomPayload["warRoom"];
          error?: string;
        };
        if (!res.ok) {
          showNotice(data.error || "Không thể cập nhật slot.");
          return;
        }
        if (data.warRoom) {
          setWarRoom(data.warRoom);
        }
        if (action === "claim") showNotice("Đã khóa slot vào đội hình!");
        if (action === "leave") showNotice("Đã rời khỏi slot.");
        if (action === "reset") showNotice("Đã reset toàn bộ bảng War Room Sandbox.");
      } catch {
        showNotice("Lỗi kết nối khi cập nhật slot.");
      } finally {
        setBusySlotId(null);
      }
    },
    [authHeaders, showNotice]
  );

  const roleSummary = useMemo(() => {
    const slots = warRoom?.slots || [];
    const counts = { TANK: [0, 0], HEAL: [0, 0], SUPPORT: [0, 0], DPS: [0, 0] };
    for (const s of slots) {
      counts[s.role][1] += 1;
      if (s.assigneeId) counts[s.role][0] += 1;
    }
    return counts;
  }, [warRoom]);

  const myCurrentSlot = useMemo(() => {
    if (!user || !warRoom) return null;
    return warRoom.slots.find((s) => s.assigneeId === user.discordId) || null;
  }, [user, warRoom]);

  const filteredLeaderboard = useMemo(() => {
    const rows = hub?.siphoned.leaderboard || [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => r.name.toLowerCase().includes(q));
  }, [hub, searchQuery]);

  const filledTotal = (warRoom?.slots || []).filter((s) => Boolean(s.assigneeId)).length;
  const totalSlots = (warRoom?.slots || []).length || 10;

  return (
    <main className="mx-auto max-w-5xl px-3 py-3 sm:px-5 sm:py-5 text-[#eef1ff]">
      {/* Thanh Command Header */}
      <header className="glass rounded-2xl p-3.5 sm:p-4 mb-3.5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-xl bg-gradient-to-br from-[#8b9cff]/30 to-[#67e8f9]/20 border border-[#8b9cff]/40 flex items-center justify-center shrink-0">
            <Sparkles className="h-5 w-5 text-[#67e8f9]" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-base sm:text-lg font-extrabold tracking-tight truncate">
                TNC Command Deck
              </h1>
              <span className="text-[11px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-[#67e8f9]/15 text-[#67e8f9] border border-[#67e8f9]/30">
                {modeLabel}
              </span>
              {thermalThrottle && (
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-400/30">
                  Eco Mode
                </span>
              )}
            </div>
            <div className="flex items-center gap-3 text-xs text-[#8b90b8] mt-0.5 flex-wrap">
              <span className="inline-flex items-center gap-1 font-mono text-[#eef1ff]">
                <Clock className="h-3.5 w-3.5 text-[#fbbf77]" />
                {clock.utcTime}
              </span>
              <span>Bảo trì Asia: {clock.maintCountdown}</span>
            </div>
          </div>
        </div>

        {/* User Badge */}
        {user && (
          <div className="flex items-center justify-between sm:justify-end gap-2.5 bg-[#05060f]/60 border border-[#232a4d] rounded-xl px-3 py-2">
            <div className="flex items-center gap-2 min-w-0">
              {user.avatar ? (
                <img
                  src={user.avatar}
                  alt=""
                  className="h-7 w-7 rounded-full border border-[#8b9cff]/40"
                />
              ) : (
                <div className="h-7 w-7 rounded-full bg-[#141833] border border-[#232a4d] flex items-center justify-center text-xs font-bold text-[#8b9cff]">
                  {user.username.slice(0, 1).toUpperCase()}
                </div>
              )}
              <div className="min-w-0">
                <div className="text-xs font-bold truncate max-w-[140px]">
                  {hub?.profile?.ign || user.username}
                </div>
                <div className="text-[11px] text-[#8b90b8]">
                  {user.isOfficer ? "Officer / Admin" : "TNC Member"}
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                fetchWarRoom().catch(() => {});
                fetchHub().catch(() => {});
                showNotice("Đã làm mới dữ liệu trực tiếp.");
              }}
              className="min-h-[36px] min-w-[36px] rounded-lg bg-[#141833] hover:bg-[#1d2348] border border-[#232a4d] flex items-center justify-center transition"
              title="Làm mới"
            >
              <RefreshCw className="h-4 w-4 text-[#67e8f9]" />
            </button>
          </div>
        )}
      </header>

      {/* Toast Notice */}
      {notice && (
        <div className="mb-3 rounded-xl border border-[#67e8f9]/40 bg-[#67e8f9]/10 px-3.5 py-2.5 text-xs sm:text-sm font-medium text-[#a5f3fc]">
          {notice}
        </div>
      )}

      {/* Navigation Tabs (Touch-friendly >= 44px) */}
      <nav className="grid grid-cols-2 gap-2 mb-4">
        <button
          type="button"
          onClick={() => setActiveTab("war-room")}
          className={`min-h-[46px] rounded-xl font-bold text-sm flex items-center justify-center gap-2 border transition ${
            activeTab === "war-room"
              ? "bg-[#8b9cff]/20 border-[#8b9cff] text-white shadow-[0_0_20px_rgba(139,156,255,0.25)]"
              : "glass text-[#8b90b8] hover:text-white"
          }`}
        >
          <Swords className="h-4 w-4 text-[#67e8f9]" />
          <span>War Room ({filledTotal}/{totalSlots})</span>
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("live-hub")}
          className={`min-h-[46px] rounded-xl font-bold text-sm flex items-center justify-center gap-2 border transition ${
            activeTab === "live-hub"
              ? "bg-[#fbbf77]/20 border-[#fbbf77] text-white shadow-[0_0_20px_rgba(251,191,119,0.2)]"
              : "glass text-[#8b90b8] hover:text-white"
          }`}
        >
          <Crown className="h-4 w-4 text-[#fbbf77]" />
          <span>Live SP Hub</span>
        </button>
      </nav>

      {/* Loading / Error State */}
      {loading ? (
        <div className="glass rounded-2xl p-10 text-center text-sm text-[#8b90b8]">
          Đang kết nối TNC Command Deck...
        </div>
      ) : errorMsg ? (
        <div className="glass rounded-2xl p-6 border border-rose-500/40 bg-rose-500/10">
          <h2 className="text-base font-bold text-rose-300 mb-1">Chưa kết nối được phiên</h2>
          <p className="text-xs sm:text-sm text-rose-100/80 mb-3">{errorMsg}</p>
          <p className="text-xs text-[#8b90b8]">
            Mẹo: Mở từ nút <strong>Mở TNC Mini-App</strong> trong kênh <code>#lab-activity-app</code> trên Discord,
            hoặc đăng nhập trang Dashboard trước nếu muốn xem bản Web Preview.
          </p>
        </div>
      ) : activeTab === "war-room" ? (
        /* ================= TAB 1: WAR ROOM SANDBOX ================= */
        <section className="space-y-3.5">
          {/* Summary Bar */}
          <div className="glass rounded-2xl p-3.5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="text-xs font-bold uppercase tracking-wider text-[#67e8f9]">
                Sandbox Preview • Đồng bộ thời gian thực
              </div>
              <div className="text-sm sm:text-base font-extrabold mt-0.5">
                {warRoom?.title}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {(["TANK", "HEAL", "SUPPORT", "DPS"] as const).map((r) => (
                <span
                  key={r}
                  className={`text-xs font-bold px-2.5 py-1 rounded-lg border ${ROLE_STYLES[r].pill}`}
                >
                  {ROLE_STYLES[r].label} {roleSummary[r][0]}/{roleSummary[r][1]}
                </span>
              ))}
              {myCurrentSlot && (
                <button
                  type="button"
                  disabled={busySlotId !== null}
                  onClick={() => handleSlotAction("leave")}
                  className="min-h-[36px] px-3 rounded-lg text-xs font-bold bg-rose-500/20 text-rose-200 border border-rose-400/40 hover:bg-rose-500/30 transition"
                >
                  Rời slot ({myCurrentSlot.label})
                </button>
              )}
              {user?.isOfficer && (
                <button
                  type="button"
                  disabled={busySlotId !== null}
                  onClick={() => handleSlotAction("reset")}
                  className="min-h-[36px] px-3 rounded-lg text-xs font-bold bg-[#141833] text-[#fbbf77] border border-[#fbbf77]/40 hover:bg-[#1e244a] inline-flex items-center gap-1.5 transition"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Reset Test
                </button>
              )}
            </div>
          </div>

          {/* 2 Parties Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
            {([1, 2] as const).map((partyNo) => {
              const partySlots = (warRoom?.slots || []).filter((s) => s.party === partyNo);
              return (
                <div key={partyNo} className="glass rounded-2xl p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between pb-2 border-b border-[#232a4d]">
                    <span className="text-xs font-extrabold uppercase tracking-wider text-[#8b9cff]">
                      {partyNo === 1
                        ? "Party 1 • Frontline & Sustain"
                        : "Party 2 • Clap & Pierce"}
                    </span>
                    <span className="text-xs font-mono text-[#8b90b8]">
                      {partySlots.filter((s) => s.assigneeId).length}/{partySlots.length}
                    </span>
                  </div>

                  <div className="space-y-2">
                    {partySlots.map((slot) => {
                      const style = ROLE_STYLES[slot.role];
                      const isMine = Boolean(user && slot.assigneeId === user.discordId);
                      const isTakenByOther = Boolean(slot.assigneeId && !isMine);
                      const isBusy = busySlotId === slot.slotId;

                      return (
                        <div
                          key={slot.slotId}
                          className={`rounded-xl p-2.5 border transition flex items-center justify-between gap-2.5 ${
                            slot.assigneeId
                              ? `bg-[#141833]/90 ${style.border}`
                              : "bg-[#070a1c]/70 border-[#232a4d]"
                          }`}
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <img
                              src={`/api/activity/item-icon/${encodeURIComponent(slot.weaponId)}`}
                              alt={slot.weaponName}
                              width={42}
                              height={42}
                              className="h-10 w-10 rounded-lg bg-[#05060f] border border-[#232a4d] shrink-0 object-contain"
                            />
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5">
                                <span className="text-xs sm:text-sm font-bold truncate">
                                  {slot.label}
                                </span>
                                <span
                                  className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${style.pill}`}
                                >
                                  {style.label}
                                </span>
                              </div>
                              <div className="text-[11px] text-[#8b90b8] truncate">
                                {slot.weaponName}
                              </div>
                            </div>
                          </div>

                          <div className="shrink-0">
                            {isMine ? (
                              <button
                                type="button"
                                disabled={busySlotId !== null}
                                onClick={() => handleSlotAction("leave", slot.slotId)}
                                className="min-h-[40px] px-3 rounded-lg text-xs font-bold bg-emerald-500/20 text-emerald-200 border border-emerald-400/50 hover:bg-rose-500/25 hover:text-rose-200 hover:border-rose-400/50 transition"
                              >
                                {isBusy ? "..." : "✓ Bạn (Bỏ)"}
                              </button>
                            ) : isTakenByOther ? (
                              <div className="flex items-center gap-1.5">
                                <span className="text-xs font-bold text-[#eef1ff] bg-[#05060f]/70 border border-[#232a4d] px-2.5 py-1.5 rounded-lg max-w-[115px] truncate">
                                  {slot.assigneeName}
                                </span>
                                {user?.isOfficer && (
                                  <button
                                    type="button"
                                    disabled={busySlotId !== null}
                                    onClick={() => handleSlotAction("leave", slot.slotId)}
                                    className="min-h-[36px] px-2 rounded-lg text-xs font-bold bg-rose-500/20 text-rose-300 border border-rose-400/40"
                                    title="Officer gỡ người khỏi slot"
                                  >
                                    ×
                                  </button>
                                )}
                              </div>
                            ) : (
                              <button
                                type="button"
                                disabled={busySlotId !== null}
                                onClick={() => handleSlotAction("claim", slot.slotId)}
                                className="min-h-[40px] px-3.5 rounded-lg text-xs font-bold bg-[#8b9cff]/20 hover:bg-[#8b9cff]/35 text-[#eef1ff] border border-[#8b9cff]/50 transition"
                              >
                                {isBusy ? "..." : myCurrentSlot ? "Đổi slot" : "Nhận slot"}
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ) : (
        /* ================= TAB 2: LIVE SP HUB (READ-ONLY) ================= */
        <section className="space-y-3.5">
          {/* Personal Passport & Stats */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            <div className="glass rounded-2xl p-3.5">
              <div className="text-[11px] text-[#8b90b8] flex items-center gap-1.5">
                <Shield className="h-3.5 w-3.5 text-[#67e8f9]" />
                IGN Albion
              </div>
              <div className="text-sm sm:text-base font-extrabold mt-1 truncate text-[#67e8f9]">
                {hub?.profile?.ign || "Chưa /registertnc"}
              </div>
              <div className="text-[11px] text-[#8b90b8] mt-0.5">
                {hub?.profile?.region || "Asia"}
              </div>
            </div>

            <div className="glass rounded-2xl p-3.5">
              <div className="text-[11px] text-[#8b90b8] flex items-center gap-1.5">
                <Flame className="h-3.5 w-3.5 text-[#fbbf77]" />
                Siphoned của bạn
              </div>
              <div className="text-sm sm:text-base font-extrabold mt-1 text-[#fbbf77]">
                {(hub?.siphoned.myPoints || 0).toLocaleString("en-US")} SP
              </div>
              <div className="text-[11px] text-[#8b90b8] mt-0.5">
                {hub?.siphoned.myRank ? `Hạng #${hub.siphoned.myRank}` : "Chưa có hạng"}
              </div>
            </div>

            <div className="glass rounded-2xl p-3.5">
              <div className="text-[11px] text-[#8b90b8] flex items-center gap-1.5">
                <Users className="h-3.5 w-3.5 text-[#8b9cff]" />
                Tổng quỹ SP
              </div>
              <div className="text-sm sm:text-base font-extrabold mt-1 text-[#eef1ff]">
                {(hub?.siphoned.totalPoints || 0).toLocaleString("en-US")}
              </div>
              <div className="text-[11px] text-[#8b90b8] mt-0.5">
                {hub?.siphoned.totalMembers || 0} thành viên
              </div>
            </div>

            <div className="glass rounded-2xl p-3.5">
              <div className="text-[11px] text-[#8b90b8] flex items-center gap-1.5">
                <UserCheck className="h-3.5 w-3.5 text-emerald-400" />
                Đã xác thực IGN
              </div>
              <div className="text-sm sm:text-base font-extrabold mt-1 text-emerald-300">
                {hub?.guildStats.verifiedMembers || 0}
              </div>
              <div className="text-[11px] text-[#8b90b8] mt-0.5 truncate">
                Read-Only SP
              </div>
            </div>
          </div>

          {/* Top 20 Leaderboard */}
          <div className="glass rounded-2xl p-3.5 sm:p-4">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 mb-3">
              <div>
                <h2 className="text-sm sm:text-base font-extrabold flex items-center gap-2">
                  <Crown className="h-4 w-4 text-[#fbbf77]" />
                  Top 20 Siphoned Points (Dữ liệu thật • Chỉ đọc)
                </h2>
                <p className="text-[11px] text-[#8b90b8]">
                  Cập nhật lần cuối: {hub?.siphoned.lastUpdate || "—"}
                </p>
              </div>

              <div className="relative w-full sm:w-56">
                <Search className="h-4 w-4 text-[#8b90b8] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Tìm tên thành viên..."
                  className="w-full min-h-[40px] pl-9 pr-3 rounded-xl bg-[#05060f]/80 border border-[#232a4d] text-xs sm:text-sm text-[#eef1ff] placeholder:text-[#8b90b8] focus:outline-none focus:border-[#67e8f9]"
                />
              </div>
            </div>

            <div className="space-y-1.5 max-h-[380px] overflow-y-auto pr-1">
              {filteredLeaderboard.length === 0 ? (
                <div className="text-center text-xs text-[#8b90b8] py-8">
                  Không tìm thấy thành viên khớp từ khóa.
                </div>
              ) : (
                filteredLeaderboard.map((entry) => {
                  const maxPts = Math.max(1, hub?.siphoned.leaderboard[0]?.points || 1);
                  const pct = Math.max(4, Math.round((entry.points / maxPts) * 100));
                  const isTop3 = entry.rank <= 3;
                  const rankBadge =
                    entry.rank === 1
                      ? "bg-[#fbbf77]/20 text-[#fbbf77] border-[#fbbf77]/50"
                      : entry.rank === 2
                      ? "bg-slate-300/20 text-slate-200 border-slate-300/40"
                      : entry.rank === 3
                      ? "bg-amber-600/25 text-amber-300 border-amber-500/40"
                      : "bg-[#141833] text-[#8b90b8] border-[#232a4d]";

                  return (
                    <div
                      key={`${entry.rank}-${entry.name}`}
                      className={`rounded-xl px-3 py-2.5 border ${
                        isTop3
                          ? "bg-[#141833]/85 border-[#8b9cff]/35"
                          : "bg-[#070a1c]/65 border-[#232a4d]/80"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 mb-1.5">
                        <div className="flex items-center gap-2.5 min-w-0">
                          <span
                            className={`text-xs font-extrabold w-8 h-6 rounded-md border flex items-center justify-center shrink-0 ${rankBadge}`}
                          >
                            #{entry.rank}
                          </span>
                          <span className="text-xs sm:text-sm font-bold truncate">
                            {entry.name}
                          </span>
                        </div>
                        <span className="text-xs sm:text-sm font-extrabold font-mono text-[#fbbf77] shrink-0">
                          {entry.points.toLocaleString("en-US")} SP
                        </span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-white/5 overflow-hidden">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-[#8b9cff] to-[#67e8f9]"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
