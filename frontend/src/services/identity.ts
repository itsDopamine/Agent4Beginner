/**
 * 身份启动：页面初始化时调用一次 /api/v1/identity 建立游客 Cookie 并拿到当前登录态。
 * 单应用架构只有一个后端，失败时按游客继续运行。
 */
import {apiFetch} from "@/services/http";
import {parseAuthState} from "@/services/auth";
import type {AuthState} from "@/types/auth";

let identityPromise: Promise<AuthState> | null = null;

async function bootstrapIdentity(): Promise<AuthState> {
    try {
        const response = await apiFetch("/api/v1/identity");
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
