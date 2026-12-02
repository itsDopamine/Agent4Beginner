import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI 私人厨师 | 今晚吃什么",
  description: "上传食材照片，获取能马上开做的家常菜谱。",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
