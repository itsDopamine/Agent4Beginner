import Link from "next/link";
import styles from "./status.module.css";
import {cx} from "@/utils/classes";

export default function NotFound() {
    return (
        <main className={cx(styles, "status-screen")}>
            <div className={cx(styles, "status-card")}>
                <span className={cx(styles, "status-eyebrow")}>404 · Not Found</span>
                <h1 className={cx(styles, "status-title")}>页面没找到</h1>
                <p className={cx(styles, "status-copy")}>
                    你访问的地址不存在，可能是链接有误，或这条会话已被清理。
                </p>
                <div className={cx(styles, "status-actions")}>
                    <Link href="/" className={cx(styles, "status-button")}>
                        回到首页
                    </Link>
                </div>
            </div>
        </main>
    );
}
