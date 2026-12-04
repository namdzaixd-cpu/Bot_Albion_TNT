import type { Metadata, Viewport } from "next";
import React from "react";

export const metadata: Metadata = {
  title: "TNC Command Deck • Discord Activity Preview",
  description: "Mini-App TNC OS chạy trực tiếp bên trong Discord (PC & Mobile)",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  viewportFit: "cover",
};

export default function ActivityLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <div
      className="relative z-10 min-h-screen w-full"
      style={{
        paddingTop: "var(--discord-safe-area-inset-top, env(safe-area-inset-top, 0px))",
        paddingBottom: "var(--discord-safe-area-inset-bottom, env(safe-area-inset-bottom, 0px))",
        paddingLeft: "var(--discord-safe-area-inset-left, env(safe-area-inset-left, 0px))",
        paddingRight: "var(--discord-safe-area-inset-right, env(safe-area-inset-right, 0px))",
      }}
    >
      {children}
    </div>
  );
}
