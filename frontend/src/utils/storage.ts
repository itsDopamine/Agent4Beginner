/**
 * localStorage 安全读写：隐私模式或禁用存储时不会抛错阻断页面。
 */
export function readStorage(key: string): string | null {
    if (typeof window === "undefined") return null;
    try {
        return window.localStorage.getItem(key);
    } catch {
        return null;
    }
}

export function writeStorage(key: string, value: string): void {
    if (typeof window === "undefined") return;
    try {
        window.localStorage.setItem(key, value);
    } catch (error) {
        console.error(`写入本地存储失败 (${key}):`, error);
    }
}

export function removeStorage(key: string): void {
    if (typeof window === "undefined") return;
    try {
        window.localStorage.removeItem(key);
    } catch {
        // 隐私模式下移除失败无需处理
    }
}
