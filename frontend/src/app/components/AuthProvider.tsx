"use client";

/**
 * 账号域状态容器：登录身份、登录弹窗、改名改密码。
 * 与聊天域独立；账号切换时递增 identityGeneration，聊天域据此重置会话。
 * 挂在 root layout 跨路由常驻，设置页与对话页共用同一份账号态。
 */
import {
    createContext,
    useCallback,
    useContext,
    useEffect,
    useMemo,
    useRef,
    useState,
} from "react";
import type {ReactNode} from "react";
import {
    changePassword,
    loginAccount,
    logoutAccount,
    registerAccount,
    renameAccount,
} from "@/services/auth";
import {ensureIdentity} from "@/services/identity";
import type {AuthActionResult, AuthState} from "@/types/auth";
import {AuthDialog} from "@/app/components/AuthDialog";
import type {AuthMode} from "@/app/components/AuthDialog";

interface AuthContextValue {
    account: AuthState["user"];
    authenticated: boolean;
    authReady: boolean;
    authBusy: boolean;
    // 账号切换（登录/注册/退出/改名）时递增，聊天域据此重置会话
    identityGeneration: number;
    authOpen: boolean;
    authMode: AuthMode;
    openAuth: (mode: AuthMode) => void;
    closeAuth: () => void;
    setAuthMode: (mode: AuthMode) => void;
    handleLogin: (username: string, password: string) => Promise<AuthActionResult>;
    handleRegister: (username: string, password: string) => Promise<AuthActionResult>;
    handleLogout: () => Promise<AuthActionResult>;
    handleRename: (username: string) => Promise<AuthActionResult>;
    handleChangePassword: (current: string, next: string) => Promise<AuthActionResult>;
    // 供聊天域注入"生成中"判定
    setProcessingGuard: (guard: () => boolean) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({children}: {children: ReactNode}) {
    const [auth, setAuth] = useState<AuthState>({authenticated: false, user: null});
    const [authReady, setAuthReady] = useState(false);
    const [authBusy, setAuthBusy] = useState(false);
    const [identityGeneration, setIdentityGeneration] = useState(0);
    const [authOpen, setAuthOpen] = useState(false);
    const [authMode, setAuthMode] = useState<AuthMode>("login");
    // 生成中禁止切换账号：由聊天域注入实时判定，避免跨 Context 反向依赖。
    const processingGuard = useRef<() => boolean>(() => false);

    const setProcessingGuard = useCallback((guard: () => boolean) => {
        processingGuard.current = guard;
    }, []);

    const applyIdentity = useCallback((next: AuthState) => {
        setAuth(next);
        setIdentityGeneration((value) => value + 1);
    }, []);

    useEffect(() => {
        let cancelled = false;
        void ensureIdentity().then((state) => {
            if (cancelled) return;
            setAuth(state);
            setAuthReady(true);
        });
        return () => {
            cancelled = true;
        };
    }, []);

    const guardBusy = useCallback(
        (action: string): string | null =>
            processingGuard.current()
                ? `回答生成中，请先停止生成再${action}。`
                : null,
        []
    );

    const handleLogin = useCallback(
        async (username: string, password: string): Promise<AuthActionResult> => {
            const blocked = guardBusy("登录");
            if (blocked) return {ok: false, error: blocked};
            setAuthBusy(true);
            try {
                const result = await loginAccount(username.trim(), password);
                applyIdentity({authenticated: true, user: result.user});
                return {ok: true, mergedSessions: result.mergedSessions};
            } catch (error) {
                return {
                    ok: false,
                    error: error instanceof Error ? error.message : "登录失败，请稍后重试。",
                };
            } finally {
                setAuthBusy(false);
            }
        },
        [applyIdentity, guardBusy]
    );

    const handleRegister = useCallback(
        async (username: string, password: string): Promise<AuthActionResult> => {
            const blocked = guardBusy("注册");
            if (blocked) return {ok: false, error: blocked};
            setAuthBusy(true);
            try {
                const result = await registerAccount(username.trim(), password);
                applyIdentity({authenticated: true, user: result.user});
                return {ok: true, mergedSessions: result.mergedSessions};
            } catch (error) {
                return {
                    ok: false,
                    error: error instanceof Error ? error.message : "注册失败，请稍后重试。",
                };
            } finally {
                setAuthBusy(false);
            }
        },
        [applyIdentity, guardBusy]
    );

    const handleLogout = useCallback(async (): Promise<AuthActionResult> => {
        const blocked = guardBusy("退出登录");
        if (blocked) return {ok: false, error: blocked};
        setAuthBusy(true);
        try {
            await logoutAccount();
            applyIdentity({authenticated: false, user: null});
            return {ok: true};
        } catch (error) {
            return {
                ok: false,
                error: error instanceof Error ? error.message : "退出登录失败，请稍后重试。",
            };
        } finally {
            setAuthBusy(false);
        }
    }, [applyIdentity, guardBusy]);

    const handleRename = useCallback(
        async (username: string): Promise<AuthActionResult> => {
            const blocked = guardBusy("修改用户名");
            if (blocked) return {ok: false, error: blocked};
            setAuthBusy(true);
            try {
                const user = await renameAccount(username);
                setAuth((prev) => ({...prev, user}));
                return {ok: true};
            } catch (error) {
                return {
                    ok: false,
                    error: error instanceof Error ? error.message : "修改用户名失败，请稍后重试。",
                };
            } finally {
                setAuthBusy(false);
            }
        },
        [guardBusy]
    );

    const handleChangePassword = useCallback(
        async (current: string, next: string): Promise<AuthActionResult> => {
            const blocked = guardBusy("修改密码");
            if (blocked) return {ok: false, error: blocked};
            setAuthBusy(true);
            try {
                await changePassword(current, next);
                return {ok: true};
            } catch (error) {
                return {
                    ok: false,
                    error: error instanceof Error ? error.message : "修改密码失败，请稍后重试。",
                };
            } finally {
                setAuthBusy(false);
            }
        },
        [guardBusy]
    );

    const openAuth = useCallback((mode: AuthMode) => {
        setAuthMode(mode);
        setAuthOpen(true);
    }, []);
    const closeAuth = useCallback(() => setAuthOpen(false), []);

    const value = useMemo<AuthContextValue>(
        () => ({
            account: auth.user,
            authenticated: auth.authenticated,
            authReady,
            authBusy,
            identityGeneration,
            authOpen,
            authMode,
            openAuth,
            closeAuth,
            setAuthMode,
            handleLogin,
            handleRegister,
            handleLogout,
            handleRename,
            handleChangePassword,
            setProcessingGuard,
        }),
        [
            auth.user,
            auth.authenticated,
            authReady,
            authBusy,
            identityGeneration,
            authOpen,
            authMode,
            openAuth,
            closeAuth,
            handleLogin,
            handleRegister,
            handleLogout,
            handleRename,
            handleChangePassword,
            setProcessingGuard,
        ]
    );

    return (
        <AuthContext.Provider value={value}>
            {children}
            {/* 弹窗跨路由常驻：chat 与 settings 的 openAuth 都能唤起 */}
            {authOpen && (
                <AuthDialog
                    mode={authMode}
                    busy={authBusy}
                    onModeChange={setAuthMode}
                    onClose={closeAuth}
                    onLogin={handleLogin}
                    onRegister={handleRegister}
                />
            )}
        </AuthContext.Provider>
    );
}

export function useAuth(): AuthContextValue {
    const context = useContext(AuthContext);
    if (!context) throw new Error("useAuth 必须在 AuthProvider 内使用");
    return context;
}
