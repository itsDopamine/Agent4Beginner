import type {Metadata, Viewport} from "next";
import "./globals.css";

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
  // 统一主题挂在 body：主应用、error/not-found 状态页都继承同一套变量，
  // 不再出现"主界面换了主题、状态页还是旧主题"的分裂。
  return (
    <html lang="zh-CN">
      <body className="theme-app">{children}</body>
    </html>
  );
}
