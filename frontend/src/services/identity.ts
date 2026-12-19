/**
 * 匿名身份启动：页面初始化时调用一次 /api/v1/identity 以拿到 HttpOnly Cookie。
 * 同一 host 下 8001/8002 共享 Cookie；默认先请求当前可用后端（8001），失败回退 8002。
 * 全部失败时允许页面继续运行，只记录错误。
 */
import {AGENTS, AGENT_ORDER} from "@/config/agents";
import {apiFetch} from "@/services/http";

let identityPromise: Promise<void> | null = null;

async function bootstrapIdentity(): Promise<void> {
    let lastError: unknown = null;
    for (const agent of AGENT_ORDER) {
        try {
            await apiFetch(agent, "/api/v1/identity");
            return;
        } catch (error) {
            lastError = error;
            console.error(`建立 ${AGENTS[agent].name} 匿名身份失败:`, error);
        }
    }
    console.error("匿名身份建立失败，页面继续运行。", lastError);
}

export function ensureIdentity(): Promise<void> {
    if (!identityPromise) {
        identityPromise = bootstrapIdentity();
    }
    return identityPromise;
}
