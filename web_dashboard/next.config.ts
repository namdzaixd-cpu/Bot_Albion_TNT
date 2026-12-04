import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Không lộ "X-Powered-By: Next.js" cho kẻ dò quét
  poweredByHeader: false,

  async headers() {
    return [
      {
        // Bảo vệ toàn bộ trang dashboard cũ chống clickjacking
        source: "/((?!activity).*)",
        headers: [
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=()",
          },
          {
            key: "Strict-Transport-Security",
            value: "max-age=63072000; includeSubDomains; preload",
          },
        ],
      },
      {
        // Riêng /activity chỉ cho phép nhúng trong iframe chính chủ của Discord
        source: "/activity/:path*",
        headers: [
          {
            key: "Content-Security-Policy",
            value: "frame-ancestors https://discord.com https://*.discordsays.com",
          },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Strict-Transport-Security",
            value: "max-age=63072000; includeSubDomains; preload",
          },
        ],
      },
      {
        // Route gốc /activity
        source: "/activity",
        headers: [
          {
            key: "Content-Security-Policy",
            value: "frame-ancestors https://discord.com https://*.discordsays.com",
          },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Strict-Transport-Security",
            value: "max-age=63072000; includeSubDomains; preload",
          },
        ],
      },
      {
        // API không được cache ở CDN/trình duyệt — tránh rò dữ liệu guild
        source: "/api/:path*",
        headers: [
          { key: "Cache-Control", value: "no-store, max-age=0" },
        ],
      },
    ];
  },
};

export default nextConfig;
