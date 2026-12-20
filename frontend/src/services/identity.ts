/**
 * 身份启动：页面初始化时调用一次 /api/v1/identity 拿到游客 Cookie 与当前登录态。
 * 两个服务接口一致且共用同 host Cookie；按 8001、8002 顺序尝试，全部失败时按游客继续运行。
 */
import {apiFetchAnyAgent} from "@/services/http";
import {parseAuthState} from "@/services/auth";
import type {AuthState} from "@/types/auth";

let identityPromise: Promise<AuthState> | null = null;

async function bootstrapIdentity(): Promise<AuthState> {
    try {
        const response = await apiFetchAnyAgent("/api/v1/identity");
        const data = await response.json();
        return parseAuthState(data);
    } catch (error) {
        console.error("建立身份会话失败，页面按游客继续运行。", error);
        return {authenticated: false, user: null};
    }
}

export function ensureIdentity(): Promise<AuthState> {
    if (!identityPromise) {
        identityPromise = bootstrapIdentity();
    }
    return identityPromise;
}
