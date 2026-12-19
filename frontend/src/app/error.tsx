"use client";

import {useEffect} from "react";
import {RotateCcw} from "lucide-react";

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
        <main className="status-screen">
            <div className="status-card">
                <span className="status-eyebrow">Kitchen Note</span>
                <h1 className="status-title">这一页好像烧糊了</h1>
                <p className="status-copy">
                    页面渲染时出了点状况，可以重试一次；如果问题持续，请刷新页面。
                </p>
                <div className="status-actions">
                    <button type="button" className="status-button" onClick={() => reset()}>
                        <RotateCcw size={15}/>
                        再试一次
                    </button>
                </div>
            </div>
        </main>
    );
}
