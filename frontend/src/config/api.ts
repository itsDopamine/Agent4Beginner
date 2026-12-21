/**
 * 单应用后端地址配置。从 agents.ts 抽出，避免通用请求层反向依赖模式配置。
 * 保留 NEXT_PUBLIC_API_BASE 兼容旧部署：显式空串表示同源，未设置则按当前主机 + 8001 拼接。
 */
function defaultBase(): string {
    const host =
        typeof window !== "undefined" && window.location.hostname
            ? window.location.hostname
            : "localhost";
    return `http://${host}:8001`;
}

function resolveBase(envValue: string | undefined): string {
    if (envValue !== undefined) return envValue.replace(/\/$/, "");
    return defaultBase();
}

export const API_BASE = resolveBase(process.env.NEXT_PUBLIC_API_BASE);
