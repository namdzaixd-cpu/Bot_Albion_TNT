import { NextRequest, NextResponse } from "next/server";
import { authenticateActivityRequest } from "@/lib/activityAuth";
import { fetchAllRows } from "@/lib/fetchAllRows";
import { supabase } from "@/lib/supabaseServer";

interface EconomyRow {
  user_id: string;
  silver_pieces: number;
}

interface RegistryRow {
  discord_id: string;
  player_id: string;
  ign: string;
  region: string;
  registered_at?: string;
}

export async function GET(req: NextRequest) {
  const user = await authenticateActivityRequest(req);
  if (!user) {
    return NextResponse.json({ error: "Chưa xác thực phiên TNC Activity." }, { status: 401 });
  }

  try {
    // Chỉ đọc (READ-ONLY) từ bảng Siphoned Points và member_registry hiện có — 0 ghi đè dữ liệu cũ.
    const [metaResult, registryResult, totalRegResult, economyRows] = await Promise.all([
      supabase
        .from("sp_metadata")
        .select("last_update")
        .eq("id", 1)
        .maybeSingle(),
      supabase
        .from("member_registry")
        .select("discord_id, player_id, ign, region, registered_at")
        .eq("discord_id", user.discordId)
        .maybeSingle(),
      supabase
        .from("member_registry")
        .select("discord_id", { count: "exact", head: true }),
      fetchAllRows<EconomyRow>((from, to) =>
        supabase
          .from("user_economy")
          .select("user_id, silver_pieces", { count: "exact" })
          .order("user_id", { ascending: true })
          .range(from, to)
      ),
    ]);

    if (metaResult.error) {
      throw new Error(metaResult.error.message);
    }

    economyRows.sort(
      (a, b) =>
        (b.silver_pieces ?? 0) - (a.silver_pieces ?? 0) ||
        (a.user_id < b.user_id ? -1 : a.user_id > b.user_id ? 1 : 0)
    );

    const profile = (registryResult.data as RegistryRow | null) ?? null;
    const ignLower = profile?.ign?.toLowerCase() ?? "";

    let myRank: number | null = null;
    let myPoints = 0;
    for (let i = 0; i < economyRows.length; i += 1) {
      const row = economyRows[i];
      const uid = String(row.user_id || "");
      if (uid === user.discordId || (ignLower && uid.toLowerCase() === ignLower)) {
        myRank = i + 1;
        myPoints = Number(row.silver_pieces || 0);
        break;
      }
    }

    const totalSpPool = economyRows.reduce(
      (sum, row) => sum + Math.max(0, Number(row.silver_pieces || 0)),
      0
    );

    return NextResponse.json({
      user,
      profile: profile
        ? {
            ign: profile.ign,
            playerId: profile.player_id,
            region: profile.region || "Asia",
            registeredAt: profile.registered_at || null,
          }
        : null,
      siphoned: {
        lastUpdate: metaResult.data?.last_update || "Chưa có dữ liệu",
        totalMembers: economyRows.length,
        totalPoints: totalSpPool,
        myRank,
        myPoints,
        leaderboard: economyRows.slice(0, 20).map((row, idx) => ({
          rank: idx + 1,
          name: row.user_id,
          points: Number(row.silver_pieces || 0),
        })),
      },
      guildStats: {
        verifiedMembers: totalRegResult.count ?? 0,
      },
      serverTimeUtc: new Date().toISOString(),
    });
  } catch (err) {
    console.error("[activity/hub] Lỗi tải dữ liệu:", err);
    return NextResponse.json(
      { error: "Không thể tải dữ liệu TNC Live Hub." },
      { status: 500 }
    );
  }
}
