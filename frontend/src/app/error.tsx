"use client";

import {useEffect} from "react";
import {RotateCcw} from "lucide-react";
import styles from "./status.module.css";
import {cx} from "@/utils/classes";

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

    return (
        <main className={cx(styles, "status-screen")}>
            <div className={cx(styles, "status-card")}>
                <span className={cx(styles, "status-eyebrow")}>Kitchen Note</span>
                <h1 className={cx(styles, "status-title")}>这一页好像烧糊了</h1>
                <p className={cx(styles, "status-copy")}>
                    页面渲染时出了点状况，可以重试一次；如果问题持续，请刷新页面。
                </p>
                <div className={cx(styles, "status-actions")}>
                    <button type="button" className={cx(styles, "status-button")} onClick={() => reset()}>
                        <RotateCcw size={15}/>
                        再试一次
                    </button>
                </div>
            </div>
        </main>
    );
}
