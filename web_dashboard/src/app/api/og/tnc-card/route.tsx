import { ImageResponse } from "next/og";
import { NextRequest, NextResponse } from "next/server";
import { verifyBearerSecret } from "@/lib/activityAuth";
import { fetchAllRows } from "@/lib/fetchAllRows";
import { supabase } from "@/lib/supabaseServer";
import { WOW_LAB_STORAGE_KEY, normalizeLabState } from "@/lib/wowLabDefaults";

export const runtime = "nodejs";

const ROLE_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  TANK: { bg: "rgba(59,130,246,0.18)", border: "#3b82f6", text: "#93c5fd" },
  HEAL: { bg: "rgba(16,185,129,0.18)", border: "#10b981", text: "#6ee7b7" },
  SUPPORT: { bg: "rgba(168,85,247,0.18)", border: "#a855f7", text: "#d8b4fe" },
  DPS: { bg: "rgba(244,63,94,0.18)", border: "#f43f5e", text: "#fda4af" },
};

async function fetchIconDataUri(itemId: string): Promise<string | null> {
  try {
    const res = await fetch(
      `https://render.albiononline.com/v1/item/${encodeURIComponent(itemId)}.png?size=64`,
      { signal: AbortSignal.timeout(2000) }
    );
    if (!res.ok) return null;
    const buf = Buffer.from(await res.arrayBuffer());
    return `data:image/png;base64,${buf.toString("base64")}`;
  } catch {
    return null;
  }
}

export async function GET(req: NextRequest) {
  // Fail-Closed: chỉ Bot Python có đúng WEBHOOK_SECRET mới gọi được route render ảnh
  if (!verifyBearerSecret(req.headers.get("authorization"), process.env.WEBHOOK_SECRET)) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const mode = req.nextUrl.searchParams.get("mode") || "sp_board";

  try {
    if (mode === "comp_sheet") {
      const { data: rawRow } = await supabase
        .from("json_storage")
        .select("data")
        .eq("file_name", WOW_LAB_STORAGE_KEY)
        .maybeSingle();

      const state = normalizeLabState(rawRow?.data);
      const slots = state.war_room.slots;
      const filledCount = slots.filter((s) => Boolean(s.assigneeId)).length;

      const iconPairs = await Promise.all(
        slots.map(async (s) => [s.slotId, await fetchIconDataUri(s.weaponId)] as const)
      );
      const iconMap = new Map(iconPairs);

      const party1 = slots.filter((s) => s.party === 1);
      const party2 = slots.filter((s) => s.party === 2);

      return new ImageResponse(
        (
          <div
            style={{
              width: "960px",
              height: "540px",
              display: "flex",
              flexDirection: "column",
              background: "linear-gradient(135deg, #05060f 0%, #0d1024 55%, #071329 100%)",
              color: "#eef1ff",
              padding: "28px 32px",
              fontFamily: "sans-serif",
            }}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                borderBottom: "1px solid rgba(139,156,255,0.25)",
                paddingBottom: "14px",
                marginBottom: "18px",
              }}
            >
              <div style={{ display: "flex", flexDirection: "column" }}>
                <div style={{ fontSize: 13, letterSpacing: 2, color: "#67e8f9", fontWeight: 700 }}>
                  TNC WAR ROOM • LIVE TACTICAL COMP SHEET
                </div>
                <div style={{ fontSize: 26, fontWeight: 800, marginTop: 4 }}>
                  {state.war_room.title}
                </div>
              </div>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  padding: "8px 16px",
                  borderRadius: "12px",
                  background: "rgba(251,191,119,0.14)",
                  border: "1px solid rgba(251,191,119,0.45)",
                  color: "#fbbf77",
                  fontSize: 18,
                  fontWeight: 800,
                }}
              >
                {`${filledCount} / ${slots.length} READY`}
              </div>
            </div>

            <div style={{ display: "flex", gap: "20px", flex: 1 }}>
              {[
                { title: "PARTY 1 • FRONTLINE & SUSTAIN", items: party1 },
                { title: "PARTY 2 • CLAP & PIERCE", items: party2 },
              ].map((group) => (
                <div
                  key={group.title}
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    flex: 1,
                    background: "rgba(13,16,36,0.75)",
                    border: "1px solid rgba(139,156,255,0.2)",
                    borderRadius: "14px",
                    padding: "14px",
                    gap: "9px",
                  }}
                >
                  <div style={{ fontSize: 12, fontWeight: 700, color: "#8b9cff", letterSpacing: 1.4 }}>
                    {group.title}
                  </div>
                  {group.items.map((slot) => {
                    const rc = ROLE_COLORS[slot.role] || ROLE_COLORS.DPS;
                    const iconSrc = iconMap.get(slot.slotId);
                    return (
                      <div
                        key={slot.slotId}
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          background: slot.assigneeId
                            ? "rgba(20,24,51,0.95)"
                            : "rgba(10,14,32,0.55)",
                          border: `1px solid ${slot.assigneeId ? rc.border : "rgba(139,156,255,0.14)"}`,
                          borderRadius: "10px",
                          padding: "7px 10px",
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                          {iconSrc ? (
                            <img
                              src={iconSrc}
                              width={38}
                              height={38}
                              alt=""
                              style={{ borderRadius: "8px", background: "#05060f" }}
                            />
                          ) : (
                            <div
                              style={{
                                width: 38,
                                height: 38,
                                borderRadius: 8,
                                background: rc.bg,
                                border: `1px solid ${rc.border}`,
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "center",
                                fontSize: 11,
                                fontWeight: 800,
                                color: rc.text,
                              }}
                            >
                              {slot.role.slice(0, 3)}
                            </div>
                          )}
                          <div style={{ display: "flex", flexDirection: "column" }}>
                            <div style={{ fontSize: 14, fontWeight: 700, color: "#eef1ff" }}>
                              {slot.label}
                            </div>
                            <div style={{ fontSize: 11, color: "#8b90b8" }}>{slot.weaponName}</div>
                          </div>
                        </div>
                        <div
                          style={{
                            display: "flex",
                            padding: "4px 10px",
                            borderRadius: "8px",
                            fontSize: 13,
                            fontWeight: 700,
                            background: slot.assigneeId ? rc.bg : "rgba(139,144,184,0.1)",
                            color: slot.assigneeId ? rc.text : "#6b7299",
                          }}
                        >
                          {slot.assigneeName ? slot.assigneeName.slice(0, 16) : "OPEN SLOT"}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        ),
        { width: 960, height: 540 }
      );
    }

    // Default: mode === "sp_board" — READ-ONLY Top 5 Siphoned Points Infographic
    const [metaRes, economyRows] = await Promise.all([
      supabase.from("sp_metadata").select("last_update").eq("id", 1).maybeSingle(),
      fetchAllRows<{ user_id: string; silver_pieces: number }>((from, to) =>
        supabase
          .from("user_economy")
          .select("user_id, silver_pieces", { count: "exact" })
          .order("user_id", { ascending: true })
          .range(from, to)
      ),
    ]);

    economyRows.sort(
      (a, b) =>
        (b.silver_pieces ?? 0) - (a.silver_pieces ?? 0) ||
        (a.user_id < b.user_id ? -1 : 1)
    );

    const top5 = economyRows.slice(0, 5);
    const maxPts = Math.max(1, top5[0]?.silver_pieces || 1);
    const totalPool = economyRows.reduce((s, r) => s + Math.max(0, r.silver_pieces || 0), 0);
    const lastUpdate = metaRes.data?.last_update || "Live";

    const medalColors = ["#fbbf77", "#cbd5e1", "#f59e0b", "#8b9cff", "#67e8f9"];

    return new ImageResponse(
      (
        <div
          style={{
            width: "960px",
            height: "540px",
            display: "flex",
            flexDirection: "column",
            background: "linear-gradient(135deg, #05060f 0%, #0d1024 60%, #10173a 100%)",
            color: "#eef1ff",
            padding: "30px 36px",
            fontFamily: "sans-serif",
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              borderBottom: "1px solid rgba(139,156,255,0.25)",
              paddingBottom: "16px",
              marginBottom: "22px",
            }}
          >
            <div style={{ display: "flex", flexDirection: "column" }}>
              <div style={{ fontSize: 13, letterSpacing: 2.2, color: "#67e8f9", fontWeight: 700 }}>
                THE NORTHERN CONSTELLATIONS • SIPHONED HALL OF FAME
              </div>
              <div style={{ fontSize: 30, fontWeight: 800, marginTop: 4 }}>
                TOP 5 SIPHONED POINTS
              </div>
            </div>
            <div style={{ display: "flex", gap: "12px" }}>
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  padding: "8px 14px",
                  borderRadius: "12px",
                  background: "rgba(139,156,255,0.12)",
                  border: "1px solid rgba(139,156,255,0.3)",
                }}
              >
                <div style={{ fontSize: 11, color: "#8b90b8" }}>MEMBERS</div>
                <div style={{ fontSize: 18, fontWeight: 800, color: "#67e8f9" }}>
                  {economyRows.length}
                </div>
              </div>
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  padding: "8px 14px",
                  borderRadius: "12px",
                  background: "rgba(251,191,119,0.12)",
                  border: "1px solid rgba(251,191,119,0.35)",
                }}
              >
                <div style={{ fontSize: 11, color: "#8b90b8" }}>TOTAL SP</div>
                <div style={{ fontSize: 18, fontWeight: 800, color: "#fbbf77" }}>
                  {totalPool.toLocaleString("en-US")}
                </div>
              </div>
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: "14px", flex: 1 }}>
            {top5.length === 0 ? (
              <div
                style={{
                  display: "flex",
                  flex: 1,
                  alignItems: "center",
                  justifyContent: "center",
                  color: "#8b90b8",
                  fontSize: 20,
                }}
              >
                Chua co du lieu Siphoned Points
              </div>
            ) : (
              top5.map((row, idx) => {
                const pct = Math.max(8, Math.round(((row.silver_pieces || 0) / maxPts) * 100));
                const accent = medalColors[idx] || "#8b9cff";
                return (
                  <div
                    key={row.user_id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: "16px",
                      background: "rgba(13,16,36,0.8)",
                      border: `1px solid ${idx === 0 ? "rgba(251,191,119,0.5)" : "rgba(139,156,255,0.18)"}`,
                      borderRadius: "14px",
                      padding: "12px 18px",
                    }}
                  >
                    <div
                      style={{
                        width: 42,
                        height: 42,
                        borderRadius: "10px",
                        background: `${accent}22`,
                        border: `1px solid ${accent}`,
                        color: accent,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontSize: 18,
                        fontWeight: 800,
                      }}
                    >
                      {`#${idx + 1}`}
                    </div>
                    <div style={{ display: "flex", flexDirection: "column", flex: 1, gap: "6px" }}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <div style={{ fontSize: 18, fontWeight: 700, color: "#eef1ff" }}>
                          {row.user_id.slice(0, 28)}
                        </div>
                        <div style={{ fontSize: 19, fontWeight: 800, color: accent }}>
                          {`${Number(row.silver_pieces || 0).toLocaleString("en-US")} SP`}
                        </div>
                      </div>
                      <div
                        style={{
                          display: "flex",
                          width: "100%",
                          height: "8px",
                          borderRadius: "999px",
                          background: "rgba(255,255,255,0.08)",
                          overflow: "hidden",
                        }}
                      >
                        <div
                          style={{
                            width: `${pct}%`,
                            height: "100%",
                            borderRadius: "999px",
                            background: accent,
                          }}
                        />
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              marginTop: "14px",
              fontSize: 12,
              color: "#8b90b8",
            }}
          >
            <div>{`SYNC: ${lastUpdate}`}</div>
            <div>TNC LAB • READ-ONLY LIVE SNAPSHOT</div>
          </div>
        </div>
      ),
      { width: 960, height: 540 }
    );
  } catch (err) {
    console.error("[og/tnc-card] Render error:", err);
    return NextResponse.json({ error: "Không thể render ảnh TNC Card." }, { status: 500 });
  }
}
