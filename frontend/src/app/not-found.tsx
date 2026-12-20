import Link from "next/link";
import styles from "./status.module.css";
import {cx} from "@/utils/classes";

export default function NotFound() {
    return (
        <main className={cx(styles, "status-screen")}>
            <div className={cx(styles, "status-card")}>
                <span className={cx(styles, "status-eyebrow")}>404 · Kitchen Note</span>
                <h1 className={cx(styles, "status-title")}>这道菜谱没找到</h1>
                <p className={cx(styles, "status-copy")}>
                    你访问的页面不存在，可能是链接写错了，或这条会话已经被清理。
                </p>
                <div className={cx(styles, "status-actions")}>
                    <Link href="/" className={cx(styles, "status-button")}>
                        回到厨房
                    </Link>
                </div>
            </div>
        </main>
    );
}
