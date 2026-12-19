/**
 * 展示层格式化工具
 */

export function formatClock(timestamp: number): string {
    return new Date(timestamp).toLocaleTimeString("zh-CN", {
        hour: "2-digit",
        minute: "2-digit",
    });
}

export function formatTokenCount(value: number): string {
    return value.toLocaleString("zh-CN");
}

export function formatDuration(durationMs: number): string {
    if (durationMs < 1000) return `${durationMs} ms`;
    return `${(durationMs / 1000).toFixed(1)} s`;
}

export function formatQuota(percent: number | null): string {
    if (percent === null || Number.isNaN(percent)) return "—";
    return `${Math.round(percent)}%`;
}

export function quotaWidth(percent: number | null): number {
    if (percent === null || Number.isNaN(percent)) return 0;
    return Math.max(0, Math.min(100, percent));
}

export type SessionGroupKey = "today" | "week" | "older";

const DAY_MS = 24 * 60 * 60 * 1000;

export function startOfToday(): number {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
}

/**
 * 消息气泡时间：今天只显示时分，跨天补日期避免看起来倒序。
 */
export function formatMessageTime(timestamp: number, today: number = startOfToday()): string {
    const date = new Date(timestamp);
    const todayDate = new Date(today);
    const sameDay =
        date.getFullYear() === todayDate.getFullYear() &&
        date.getMonth() === todayDate.getMonth() &&
        date.getDate() === todayDate.getDate();
    if (sameDay) return formatClock(timestamp);
    const day = `${date.getMonth() + 1}/${date.getDate()}`;
    const year =
        date.getFullYear() === todayDate.getFullYear() ? "" : `${date.getFullYear()}/`;
    return `${year}${day} ${formatClock(timestamp)}`;
}

export function sessionGroupOf(timestamp: number, today: number): SessionGroupKey {
    if (timestamp >= today) return "today";
    if (timestamp >= today - 6 * DAY_MS) return "week";
    return "older";
}

export function formatSessionTime(timestamp: number, today: number): string {
    const date = new Date(timestamp);
    if (timestamp >= today) {
        return formatClock(timestamp);
    }
    const todayDate = new Date(today);
    const day = `${date.getMonth() + 1}/${date.getDate()}`;
    const year =
        date.getFullYear() === todayDate.getFullYear() ? "" : `${date.getFullYear()}/`;
    return `${year}${day}`;
}
