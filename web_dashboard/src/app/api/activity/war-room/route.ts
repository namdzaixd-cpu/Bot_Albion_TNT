import { NextRequest, NextResponse } from "next/server";
import { authenticateActivityRequest } from "@/lib/activityAuth";
import { supabase } from "@/lib/supabaseServer";
import {
  LabStorageState,
  WOW_LAB_STORAGE_KEY,
  normalizeLabState,
} from "@/lib/wowLabDefaults";

async function readLabState(): Promise<LabStorageState> {
  const { data, error } = await supabase
    .from("json_storage")
    .select("data")
    .eq("file_name", WOW_LAB_STORAGE_KEY)
    .maybeSingle();

  if (error) {
    throw new Error(error.message);
  }
  return normalizeLabState(data?.data);
}

async function writeLabState(state: LabStorageState): Promise<void> {
  const { error } = await supabase.from("json_storage").upsert(
    {
      file_name: WOW_LAB_STORAGE_KEY,
      data: state,
      updated_at: new Date().toISOString(),
    },
    { onConflict: "file_name" }
  );

  if (error) {
    throw new Error(error.message);
  }
}

export async function GET(req: NextRequest) {
  const user = await authenticateActivityRequest(req);
  if (!user) {
    return NextResponse.json({ error: "Chưa xác thực phiên TNC Activity." }, { status: 401 });
  }

  try {
    const state = await readLabState();
    return NextResponse.json({
      user,
      warRoom: state.war_room,
      objectives: state.objectives,
    });
  } catch (err) {
    console.error("[activity/war-room] GET error:", err);
    return NextResponse.json({ error: "Không thể tải War Room Sandbox." }, { status: 500 });
  }
}

export async function POST(req: NextRequest) {
  const user = await authenticateActivityRequest(req);
  if (!user) {
    return NextResponse.json({ error: "Chưa xác thực phiên TNC Activity." }, { status: 401 });
  }

  try {
    const body = (await req.json().catch(() => null)) as {
      action?: string;
      slotId?: string;
    } | null;
    const action = body?.action;
    const slotId = typeof body?.slotId === "string" ? body.slotId.trim() : "";

    const state = await readLabState();
    const nowIso = new Date().toISOString();

    if (action === "reset") {
      if (!user.isOfficer) {
        return NextResponse.json(
          { error: "Chỉ Officer/Admin mới được reset bảng War Room Sandbox." },
          { status: 403 }
        );
      }
      state.war_room.slots = state.war_room.slots.map((s) => ({
        ...s,
        assigneeId: null,
        assigneeName: null,
        assigneeAvatar: null,
        claimedAt: null,
      }));
      state.war_room.updated_at = nowIso;
      await writeLabState(state);
      return NextResponse.json({ warRoom: state.war_room });
    }

    if (action === "leave") {
      state.war_room.slots = state.war_room.slots.map((s) => {
        const matchesUser = s.assigneeId === user.discordId;
        const officerClearTarget = user.isOfficer && slotId && s.slotId === slotId;
        if (matchesUser || officerClearTarget) {
          return {
            ...s,
            assigneeId: null,
            assigneeName: null,
            assigneeAvatar: null,
            claimedAt: null,
          };
        }
        return s;
      });
      state.war_room.updated_at = nowIso;
      await writeLabState(state);
      return NextResponse.json({ warRoom: state.war_room });
    }

    if (action === "claim") {
      const target = state.war_room.slots.find((s) => s.slotId === slotId);
      if (!target) {
        return NextResponse.json({ error: "Slot không tồn tại." }, { status: 404 });
      }
      if (target.assigneeId && target.assigneeId !== user.discordId && !user.isOfficer) {
        return NextResponse.json(
          { error: `Slot này đã có ${target.assigneeName || "người khác"} đăng ký.` },
          { status: 409 }
        );
      }

      // Gỡ user khỏi slot cũ (nếu đang giữ slot khác) trước khi gán vào slot mới
      state.war_room.slots = state.war_room.slots.map((s) => {
        if (s.slotId === slotId) {
          return {
            ...s,
            assigneeId: user.discordId,
            assigneeName: user.username,
            assigneeAvatar: user.avatar,
            claimedAt: nowIso,
          };
        }
        if (s.assigneeId === user.discordId) {
          return {
            ...s,
            assigneeId: null,
            assigneeName: null,
            assigneeAvatar: null,
            claimedAt: null,
          };
        }
        return s;
      });

      state.war_room.updated_at = nowIso;
      await writeLabState(state);
      return NextResponse.json({ warRoom: state.war_room });
    }

    return NextResponse.json({ error: "Hành động không hợp lệ." }, { status: 400 });
  } catch (err) {
    console.error("[activity/war-room] POST error:", err);
    return NextResponse.json({ error: "Không thể cập nhật slot War Room." }, { status: 500 });
  }
}
