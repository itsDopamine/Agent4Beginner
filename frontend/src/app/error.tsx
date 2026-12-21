"use client";

import {useEffect} from "react";
import Link from "next/link";
import {House, RotateCcw} from "lucide-react";
import styles from "./status.module.css";
import {cx} from "@/utils/classes";

/**
 * 路由级错误页。
 *
 * 过去这里只有 reset()：它只重渲染当前路由段，若错误源是浏览器里残留的脏状态
 * （例如旧架构的 thread_id / 模式 key 指向已删除数据），重渲染会再次命中同一错误，
 * 表现为"再试一次点击无用"。现在恢复动作会先清理本应用已知的陈旧 localStorage
 * 键，再做一次整页刷新，确保回到一个干净的初始状态；同时提供"回到首页"兜底。
 */
const STALE_STORAGE_KEYS = [
    "agent0_thread_id",
    "genshin_thread_id",
    "chef_thread_id",
    "genshin_sessions_v1",
];

function clearStaleState(): void {
    if (typeof window === "undefined") return;
    for (const key of STALE_STORAGE_KEYS) {
        try {
            window.localStorage.removeItem(key);
        } catch {
            // 隐私模式或存储被禁用时忽略，保证恢复动作不被打断
        }
    }
}

export default function Error({
    error,
    reset,
}: {
    error: Error & {digest?: string};
    reset: () => void;
}) {
    useEffect(() => {
        console.error("页面渲染出错:", error);
    }, [error]);

    const retry = () => {
        clearStaleState();
        // 整页刷新能从干净的初始状态重新挂载；reset 仅重渲染当前段，无法清除脏存储。
        if (typeof window !== "undefined") {
            window.location.replace(window.location.pathname);
            return;
        }
        reset();
    };

    return (
        <main className={cx(styles, "status-screen")}>
            <div className={cx(styles, "status-card")}>
                <span className={cx(styles, "status-eyebrow")}>Something went wrong</span>
                <h1 className={cx(styles, "status-title")}>页面暂时无法加载</h1>
                <p className={cx(styles, "status-copy")}>
                    渲染时出了点状况。可以重试；如果问题持续，请回到首页重新开始。
                </p>
                <div className={cx(styles, "status-actions")}>
                    <button type="button" className={cx(styles, "status-button")} onClick={retry}>
                        <RotateCcw size={15}/>
                        再试一次
                    </button>
                    <Link href="/chat" className={cx(styles, "status-button", "status-button--subtle")}>
                        <House size={15}/>
                        回到对话
                    </Link>
                </div>
            </div>
        </main>
    );
}
