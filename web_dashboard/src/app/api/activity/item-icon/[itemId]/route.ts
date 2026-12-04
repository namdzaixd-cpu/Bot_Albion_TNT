import { NextRequest, NextResponse } from "next/server";
import { isValidAlbionItemId } from "@/lib/activityAuth";

export async function GET(
  _req: NextRequest,
  context: { params: Promise<{ itemId: string }> }
) {
  const { itemId } = await context.params;
  const cleaned = decodeURIComponent(itemId || "").trim();

  if (!isValidAlbionItemId(cleaned)) {
    return NextResponse.json({ error: "Invalid Albion item ID" }, { status: 400 });
  }

  try {
    const upstreamUrl = `https://render.albiononline.com/v1/item/${encodeURIComponent(cleaned)}.png?size=96`;
    const res = await fetch(upstreamUrl, {
      headers: { "User-Agent": "TNC-OS-Lab/1.0" },
      signal: AbortSignal.timeout(6000),
    });

    if (!res.ok) {
      return NextResponse.json({ error: "Item icon not found" }, { status: 404 });
    }

    const buffer = await res.arrayBuffer();
    return new NextResponse(buffer, {
      status: 200,
      headers: {
        "Content-Type": "image/png",
        "Cache-Control": "public, max-age=604800, immutable",
      },
    });
  } catch {
    return NextResponse.json({ error: "Failed to fetch Albion icon" }, { status: 502 });
  }
}
