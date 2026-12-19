/**
 * 账号与登录态类型
 */

export interface AccountUser {
    id: string;
    username: string;
    createdAt: number;
}

export interface AuthState {
    authenticated: boolean;
    user: AccountUser | null;
}

export interface AuthActionResult {
    ok: boolean;
    error?: string;
    mergedSessions?: number;
}

export interface AuthAccountResult {
    user: AccountUser;
    firstAccount?: boolean;
    inheritedSessions?: number;
    mergedSessions?: number;
}
