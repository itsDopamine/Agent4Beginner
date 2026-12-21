"use client";

import Link from "next/link";

/**
 * 全局错误页：替换整个 html/body，拿不到 layout 注入的主题类，
 * 所以用内联样式，并采用与 theme-app 一致的中性冷色（与其余状态页统一）。
 */
const THEME = {
    canvas: "oklch(0.968 0.01 242)",
    ink: "oklch(0.268 0.04 255)",
    inkSoft: "oklch(0.455 0.035 252)",
    accent: "oklch(0.49 0.115 255)",
    contrast: "oklch(0.985 0.006 250)",
};

export default function GlobalError({
    error,
    reset,
}: {
    error: Error & {digest?: string};
    reset: () => void;
}) {
    const retry = () => {
        if (typeof window !== "undefined") {
            for (const key of [
                "agent0_thread_id",
                "genshin_thread_id",
                "chef_thread_id",
                "genshin_sessions_v1",
            ]) {
                try {
                    window.localStorage.removeItem(key);
                } catch {
                    // 忽略存储不可用的情况
                }
            }
            window.location.replace(window.location.pathname);
            return;
        }
        reset();
    };

    return (
        <html lang="zh-CN">
            <body
                style={{
                    margin: 0,
                    minHeight: "100vh",
                    display: "grid",
                    placeItems: "center",
                    padding: 32,
                    background: THEME.canvas,
                    color: THEME.ink,
                    fontFamily: "system-ui, sans-serif",
                }}
            >
                <main style={{maxWidth: 420, textAlign: "center"}}>
                    <h1 style={{margin: "0 0 10px", fontSize: 24}}>页面暂时无法加载</h1>
                    <p style={{margin: "0 0 22px", fontSize: 14, lineHeight: 1.75, color: THEME.inkSoft}}>
                        {error.message || "页面无法正常加载，请稍后重试。"}
                    </p>
                    <div style={{display: "flex", gap: 10, justifyContent: "center"}}>
                        <button
                            type="button"
                            onClick={retry}
                            style={{
                                padding: "9px 18px",
                                border: "none",
                                borderRadius: 999,
                                background: THEME.accent,
                                color: THEME.contrast,
                                fontSize: 13.5,
                                cursor: "pointer",
                            }}
                        >
                            再试一次
                        </button>
                        <Link
                            href="/chat"
                            style={{
                                padding: "9px 18px",
                                border: `1px solid ${THEME.inkSoft}`,
                                borderRadius: 999,
                                background: "transparent",
                                color: THEME.inkSoft,
                                fontSize: 13.5,
                                textDecoration: "none",
                            }}
                        >
                            回到对话
                        </Link>
                    </div>
                </main>
            </body>
        </html>
    );
}
