import Link from "next/link";

export default function NotFound() {
    return (
        <main className="status-screen">
            <div className="status-card">
                <span className="status-eyebrow">404 · Kitchen Note</span>
                <h1 className="status-title">这道菜谱没找到</h1>
                <p className="status-copy">
                    你访问的页面不存在，可能是链接写错了，或这条会话已经被清理。
                </p>
                <div className="status-actions">
                    <Link href="/" className="status-button">
                        回到厨房
                    </Link>
                </div>
            </div>
        </main>
    );
}
