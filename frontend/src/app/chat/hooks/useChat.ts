"use client";

/**
 * 聊天状态机编排层：组合状态容器、会话管理、消息流三个 hook，并管理侧栏开关。
 * 账号态来自 useAuth()；账号切换时 identityGeneration 递增，这里据此重置会话。
 * 单应用 / 单 thread 架构：
 * - 全局只有一个 thread_id 与一份会话列表；activeAgent 只表示「当前输入模式」（默认 general）。
 * - 切换模式不清空历史、不新建会话；每条消息带 agent 标签，同一会话可混合多模式问答。
 */
import {useCallback, useEffect, useState} from "react";
import {AGENTS, DEFAULT_AGENT} from "@/config/agents";
import {useAuth} from "@/app/components/AuthProvider";
import type {AgentKey} from "@/types/chat";
import {useChatStore} from "@/app/chat/hooks/useChatStore";
import {useChatSessions} from "@/app/chat/hooks/useChatSessions";
import {useChatStream} from "@/app/chat/hooks/useChatStream";

export function useChat() {
    const {authReady, identityGeneration, setProcessingGuard} = useAuth();
    const [activeAgent, setActiveAgent] = useState<AgentKey>(DEFAULT_AGENT);
    const [sidebarOpen, setSidebarOpen] = useState(false);

    const store = useChatStore();
    const {chat, chatRef} = store;
    const {applyIdentity: resetSessionsForIdentity, ...sessions} = useChatSessions(store);
    const stream = useChatStream({
        store,
        activeAgent,
        refreshSessions: sessions.refreshSessions,
    });

    const openSidebar = useCallback(() => setSidebarOpen(true), []);
    const closeSidebar = useCallback(() => setSidebarOpen(false), []);

    // 把"生成中"判定注入账号域，避免账号层反向依赖聊天 Context。
    useEffect(() => {
        setProcessingGuard(() => chatRef.current.processing);
    }, [chatRef, setProcessingGuard]);

    // 账号身份就绪或切换（登录/注册/退出/改名）时，让会话层按新身份重置并拉取列表。
    // 首次就绪（generation=0）不强制换 thread；之后每次账号动作都重置线程。
    useEffect(() => {
        if (!authReady) return;
        let cancelled = false;
        void resetSessionsForIdentity(identityGeneration > 0).then(() => {
            if (cancelled) return;
        });
        return () => {
            cancelled = true;
        };
        // resetSessionsForIdentity 是稳定 callback；只在身份维度变化时触发。
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [authReady, identityGeneration]);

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
        sidebarOpen,
        openSidebar,
        closeSidebar,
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
    };
}
