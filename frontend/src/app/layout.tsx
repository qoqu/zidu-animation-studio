import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "自渡动画工作室 v5.0",
  description: "Zidu Animation Studio - Canvas-based AI 漫剧生产平台",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
