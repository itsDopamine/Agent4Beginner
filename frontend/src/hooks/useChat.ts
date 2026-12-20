"use client";

/**
 * 聊天状态机编排层：组合状态容器、会话管理、消息流三个 hook，并管理账号与身份初始化。
 * 单应用 / 单 thread 架构：
 * - 全局只有一个 thread_id 与一份会话列表；activeAgent 只表示「当前输入模式」（默认 general）。
 * - 切换模式不清空历史、不新建会话；每条消息带 agent 标签，同一会话可混合多模式问答。
 */
import {useCallback, useEffect, useState} from "react";
import {AGENTS, DEFAULT_AGENT} from "@/config/agents";
import {loginAccount, logoutAccount, registerAccount} from "@/services/auth";
import {ensureIdentity} from "@/services/identity";
import type {AuthActionResult, AuthState} from "@/types/auth";
import type {AgentKey} from "@/types/chat";
import {useChatStore} from "@/hooks/useChatStore";
import {useChatSessions} from "@/hooks/useChatSessions";
import {useChatStream} from "@/hooks/useChatStream";

export function useChat() {
    const [activeAgent, setActiveAgent] = useState<AgentKey>(DEFAULT_AGENT);
    const [auth, setAuth] = useState<AuthState>({authenticated: false, user: null});
    const [authReady, setAuthReady] = useState(false);
    const [authBusy, setAuthBusy] = useState(false);

    const store = useChatStore();
    const {chat, chatRef} = store;
    const {applyIdentity: resetSessionsForIdentity, ...sessions} = useChatSessions(store);
    const stream = useChatStream({
        store,
        activeAgent,
        refreshSessions: sessions.refreshSessions,
    });

    // 身份切换：先更新账号态，再让会话层按新身份重置/拉取会话列表。
    // resetThreads=true 用于登录/注册/退出后，避免把上一个身份的 thread 带进新账号。
    const applyIdentity = useCallback(
        async (nextAuth: AuthState, resetThreads: boolean) => {
            setAuth(nextAuth);
            await resetSessionsForIdentity(resetThreads);
        },
        [resetSessionsForIdentity]
    );

    // 首次挂载：先建立/恢复身份 Cookie，再按当前身份拉取会话列表。
    useEffect(() => {
        let cancelled = false;

        const init = async () => {
            const state = await ensureIdentity();
            if (cancelled) return;
            await applyIdentity(state, false);
            if (!cancelled) setAuthReady(true);
        };

        void init();

        return () => {
            cancelled = true;
        };
    }, [applyIdentity]);

    const handleLogin = useCallback(
        async (username: string, password: string): Promise<AuthActionResult> => {
            if (chatRef.current.processing) {
                return {ok: false, error: "回答生成中，请先停止生成再登录。"};
            }
            setAuthBusy(true);
            try {
                const result = await loginAccount(username.trim(), password);
                await applyIdentity({authenticated: true, user: result.user}, true);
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
        [applyIdentity, chatRef]
    );

    const handleRegister = useCallback(
        async (username: string, password: string): Promise<AuthActionResult> => {
            if (chatRef.current.processing) {
                return {ok: false, error: "回答生成中，请先停止生成再注册。"};
            }
            setAuthBusy(true);
            try {
                const result = await registerAccount(username.trim(), password);
                await applyIdentity({authenticated: true, user: result.user}, true);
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
        [applyIdentity, chatRef]
    );

    const handleLogout = useCallback(async (): Promise<AuthActionResult> => {
        if (chatRef.current.processing) {
            return {ok: false, error: "回答生成中，请先停止生成再退出登录。"};
        }
        setAuthBusy(true);
        try {
            await logoutAccount();
            await applyIdentity({authenticated: false, user: null}, true);
            return {ok: true};
        } catch (error) {
            return {
                ok: false,
                error: error instanceof Error ? error.message : "退出登录失败，请稍后重试。",
            };
        } finally {
            setAuthBusy(false);
        }
    }, [applyIdentity, chatRef]);

    return {
        activeAgent,
        setActiveAgent,
        agents: AGENTS,
        sessions: chat.sessions,
        messages: chat.messages,
        activeTitle: chat.activeTitle,
        processing: chat.processing,
        loadingHistory: chat.loadingHistory,
        selectedModel: chat.selectedModel,
        deepThinking: chat.deepThinking,
        sessionQuery: chat.sessionQuery,
        threadId: chat.threadId,
        account: auth.user,
        authenticated: auth.authenticated,
        authReady,
        authBusy,
        setSelectedModel: stream.setSelectedModel,
        setDeepThinking: stream.setDeepThinking,
        setSessionQuery: sessions.setSessionQuery,
        handleSend: stream.handleSend,
        handleNewChat: sessions.handleNewChat,
        handleSelectSession: sessions.handleSelectSession,
        handleDeleteSession: sessions.handleDeleteSession,
        handleRenameSession: sessions.handleRenameSession,
        handleRegenerate: stream.handleRegenerate,
        stopGeneration: stream.stopGeneration,
        handleLogin,
        handleRegister,
        handleLogout,
    };
}
