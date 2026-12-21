/**
 * 账号接口：登录、注册、退出与登录态解析。单应用后端，业务错误原样展示。
 */
import {ApiError, NETWORK_ERROR_MESSAGE, apiFetch} from "@/services/http";
import type {AuthAccountResult, AuthState, AccountUser} from "@/types/auth";

export function parseAuthState(data: unknown): AuthState {
    if (!data || typeof data !== "object") {
        return {authenticated: false, user: null};
    }
    const record = data as Record<string, unknown>;
    const rawUser = record.user;
    if (record.authenticated === true && rawUser && typeof rawUser === "object") {
        const userRecord = rawUser as Record<string, unknown>;
        if (typeof userRecord.id === "string" && typeof userRecord.username === "string") {
            return {
                authenticated: true,
                user: {
                    id: userRecord.id,
                    username: userRecord.username,
                    createdAt:
                        typeof userRecord.created_at === "number"
                            ? userRecord.created_at
                            : 0,
                },
            };
        }
    }
    return {authenticated: false, user: null};
}

function parseAccountUser(data: unknown): AccountUser {
    const state = parseAuthState(data);
    if (!state.user) {
        throw new ApiError("账号响应异常，请稍后重试。");
    }
    return state.user;
}

export async function registerAccount(
    username: string,
    password: string
): Promise<AuthAccountResult> {
    const response = await apiFetch("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({username, password}),
    });
    const data = await response.json();
    const record =
        data && typeof data === "object" ? (data as Record<string, unknown>) : {};
    return {
        user: parseAccountUser(data),
        firstAccount: record.first_account === true,
        inheritedSessions:
            typeof record.inherited_sessions === "number"
                ? record.inherited_sessions
                : undefined,
        mergedSessions:
            typeof record.merged_sessions === "number" ? record.merged_sessions : undefined,
    };
}

export async function loginAccount(
    username: string,
    password: string
): Promise<AuthAccountResult> {
    const response = await apiFetch("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({username, password}),
    });
    const data = await response.json();
    const record =
        data && typeof data === "object" ? (data as Record<string, unknown>) : {};
    return {
        user: parseAccountUser(data),
        mergedSessions:
            typeof record.merged_sessions === "number" ? record.merged_sessions : undefined,
    };
}

export async function logoutAccount(): Promise<void> {
    try {
        await apiFetch("/api/v1/auth/logout", {method: "POST"});
    } catch (error) {
        if (error instanceof ApiError) throw error;
        throw new ApiError(NETWORK_ERROR_MESSAGE);
    }
}

/** 修改用户名：返回更新后的账号信息，由调用方同步进登录态。 */
export async function renameAccount(username: string): Promise<AccountUser> {
    try {
        const response = await apiFetch("/api/v1/auth/me", {
            method: "PATCH",
            body: JSON.stringify({username: username.trim()}),
        });
        return parseAccountUser(await response.json());
    } catch (error) {
        if (error instanceof ApiError) throw error;
        throw new ApiError(NETWORK_ERROR_MESSAGE);
    }
}

/** 修改密码：当前登录 token 保持有效。 */
export async function changePassword(
    currentPassword: string,
    newPassword: string
): Promise<void> {
    try {
        await apiFetch("/api/v1/auth/password", {
            method: "POST",
            body: JSON.stringify({
                current_password: currentPassword,
                new_password: newPassword,
            }),
        });
    } catch (error) {
        if (error instanceof ApiError) throw error;
        throw new ApiError(NETWORK_ERROR_MESSAGE);
    }
}
