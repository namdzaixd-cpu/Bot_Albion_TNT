export interface LabWarRoomSlot {
  slotId: string;
  party: 1 | 2;
  role: "TANK" | "HEAL" | "SUPPORT" | "DPS";
  label: string;
  weaponId: string;
  weaponName: string;
  assigneeId: string | null;
  assigneeName: string | null;
  assigneeAvatar: string | null;
  claimedAt: string | null;
}

export interface LabStorageState {
  category_id: string | null;
  channels: {
    components_v2?: string | null;
    activity_app?: string | null;
    linked_roles?: string | null;
  };
  war_room: {
    title: string;
    updated_at: string;
    slots: LabWarRoomSlot[];
  };
  objectives: Array<{
    id: string;
    label: string;
    reported_by: string;
    opens_at_ts: number;
  }>;
}

export const WOW_LAB_STORAGE_KEY = "tnc_wow_lab_v1.json";

export const DEFAULT_WAR_ROOM_SLOTS: ReadonlyArray<Omit<LabWarRoomSlot, "assigneeId" | "assigneeName" | "assigneeAvatar" | "claimedAt">> = [
  { slotId: "p1-tank-1", party: 1, role: "TANK", label: "Main Tank", weaponId: "T8_2H_MACE_MORGANA@1", weaponName: "Camlann Mace" },
  { slotId: "p1-tank-2", party: 1, role: "TANK", label: "Off-Tank / Engage", weaponId: "T8_2H_HAMMER_AVALON@1", weaponName: "Hand of Justice" },
  { slotId: "p1-heal-1", party: 1, role: "HEAL", label: "Main Healer", weaponId: "T8_2H_HOLYSTAFF_HELL@1", weaponName: "Fallen Staff" },
  { slotId: "p1-heal-2", party: 1, role: "HEAL", label: "Nature / Blight", weaponId: "T8_2H_NATURESTAFF_KEEPER@1", weaponName: "Rampant Staff" },
  { slotId: "p1-sup-1", party: 1, role: "SUPPORT", label: "Defensive Locus", weaponId: "T8_2H_ENIGMATICORB_MORGANA@1", weaponName: "Malevolent Locus" },
  { slotId: "p2-sup-1", party: 2, role: "SUPPORT", label: "Enigmatic / Oath", weaponId: "T8_2H_ARCANESTAFF@1", weaponName: "Enigmatic Staff" },
  { slotId: "p2-dps-1", party: 2, role: "DPS", label: "Clap Melee", weaponId: "T8_2H_AXE_AVALON@1", weaponName: "Realmbreaker" },
  { slotId: "p2-dps-2", party: 2, role: "DPS", label: "Pierce / Shred", weaponId: "T8_2H_CLEAVER_HELL@1", weaponName: "Carving Sword" },
  { slotId: "p2-dps-3", party: 2, role: "DPS", label: "Frost Clap", weaponId: "T8_2H_ICEGAUNTLETS_HELL@1", weaponName: "Permafrost Prism" },
  { slotId: "p2-dps-4", party: 2, role: "DPS", label: "Pierce / Ranged", weaponId: "T8_MAIN_CURSEDSTAFF_AVALON@1", weaponName: "Shadowcaller" },
];

export function createDefaultLabState(): LabStorageState {
  return {
    category_id: null,
    channels: {},
    war_room: {
      title: "TNC CTA Preview • 10-Man Core Comp",
      updated_at: new Date().toISOString(),
      slots: DEFAULT_WAR_ROOM_SLOTS.map((s) => ({
        ...s,
        assigneeId: null,
        assigneeName: null,
        assigneeAvatar: null,
        claimedAt: null,
      })),
    },
    objectives: [],
  };
}

export function normalizeLabState(raw: unknown): LabStorageState {
  const base = createDefaultLabState();
  if (!raw || typeof raw !== "object") return base;
  const obj = raw as Partial<LabStorageState>;
  const existingSlots = Array.isArray(obj.war_room?.slots) ? obj.war_room!.slots : [];
  const byId = new Map(existingSlots.map((s) => [s.slotId, s]));

  return {
    category_id: typeof obj.category_id === "string" ? obj.category_id : null,
    channels: obj.channels && typeof obj.channels === "object" ? obj.channels : {},
    war_room: {
      title: typeof obj.war_room?.title === "string" && obj.war_room.title.trim()
        ? obj.war_room.title
        : base.war_room.title,
      updated_at: typeof obj.war_room?.updated_at === "string"
        ? obj.war_room.updated_at
        : base.war_room.updated_at,
      slots: DEFAULT_WAR_ROOM_SLOTS.map((tpl) => {
        const saved = byId.get(tpl.slotId);
        return {
          ...tpl,
          assigneeId: typeof saved?.assigneeId === "string" ? saved.assigneeId : null,
          assigneeName: typeof saved?.assigneeName === "string" ? saved.assigneeName : null,
          assigneeAvatar: typeof saved?.assigneeAvatar === "string" ? saved.assigneeAvatar : null,
          claimedAt: typeof saved?.claimedAt === "string" ? saved.claimedAt : null,
        };
      }),
    },
    objectives: Array.isArray(obj.objectives) ? obj.objectives.slice(0, 10) : [],
  };
}
