import type {Metadata, Viewport} from "next";
import "./globals.css";
import {AuthProvider} from "@/app/components/AuthProvider";
import {ChatProvider} from "@/app/chat/ChatProvider";

export const metadata: Metadata = {
    title: "AI 助手工作台",
    description: "日常问答、智能菜谱与提瓦特考据，一个工作台自由切换。",
};

export const viewport: Viewport = {
    width: "device-width",
    initialScale: 1,
    // 与 theme-app 主色一致（中性档案风），不再用厨师暖色
    themeColor: "oklch(0.968 0.01 242)",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  // 账号域与聊天域两个状态容器跨路由常驻、彼此独立：
  // 主应用、设置页、error/not-found 状态页都继承同一套变量与状态。
  return (
    <html lang="zh-CN">
      <body className="theme-app">
        <AuthProvider>
          <ChatProvider>{children}</ChatProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
