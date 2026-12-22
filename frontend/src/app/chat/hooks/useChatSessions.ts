"use client";

/**
 * 会话管理：历史加载、列表刷新/搜索、新建/切换/删除/重命名、身份切换时重置。
 * 只操作会话维度状态，不碰消息流与账号。
 */
import {useCallback} from "react";
import {
    deleteChatSession,
    getChatHistory,
    getChatSessions,
    renameChatSession,
} from "@/app/chat/services/chat";
import {historyToMessages} from "@/app/chat/utils/chatHistory";
import {writeStorage} from "@/utils/storage";
import {generateUUID} from "@/utils/uuid";
import type {ChatStore, RenameSessionResult} from "@/app/chat/hooks/useChatStore";
import {
    RENAME_TITLE_MAX_LENGTH,
    THREAD_STORAGE_KEY,
} from "@/app/chat/hooks/useChatStore";
import type {ChatSession} from "@/types/chat";

export function useChatSessions(store: ChatStore) {
    const {
        setChat,
        chatRef,
        identityGenerationRef,
        historyRequestRef,
        sessionRequestRef,
        messageIdCounterRef,
        readThreadId,
    } = store;

    const loadHistory = useCallback(
        async (threadId: string) => {
            const requestId = ++historyRequestRef.current;
            setChat((prev) => ({...prev, loadingHistory: true}));
            try {
                const history = await getChatHistory(threadId);
                if (requestId !== historyRequestRef.current) return;
                const messages = historyToMessages(history ?? []);
                setChat((prev) => ({...prev, messages, loadingHistory: false}));
                messageIdCounterRef.current = Math.max(
                    messageIdCounterRef.current,
                    messages.length
                );
            } catch (error) {
                console.error("加载历史消息失败:", error);
                if (requestId === historyRequestRef.current) {
                    setChat((prev) => ({...prev, loadingHistory: false}));
                }
            }
        },
        [historyRequestRef, messageIdCounterRef, setChat]
    );

    const refreshSessions = useCallback(
        async (query?: string) => {
            const requestId = ++sessionRequestRef.current;
            const keyword = (query ?? chatRef.current.sessionQuery).trim();
            try {
                const sessions = await getChatSessions(keyword);
                if (requestId !== sessionRequestRef.current) return;
                setChat((prev) => {
                    const activeSession = sessions.find(
                        (session) => session.threadId === prev.threadId
                    );
                    return {
                        ...prev,
                        sessions,
                        // 搜索过滤后当前会话可能不在列表里，保留它原来的标题
                        activeTitle: activeSession ? activeSession.title : prev.activeTitle,
                    };
                });
            } catch (error) {
                console.error("刷新会话列表失败:", error);
            }
        },
        [chatRef, sessionRequestRef, setChat]
    );

    const setSessionQuery = useCallback(
        (query: string) => {
            setChat((prev) => ({...prev, sessionQuery: query}));
            void refreshSessions(query);
        },
        [refreshSessions, setChat]
    );

    // 按当前身份重新加载会话列表。
    // resetThreads=true 用于登录/注册/退出后：本机 thread_id 可能属于上一个身份，
    // 若账号下没有匹配会话就换新 id，避免向他人会话发消息。
    const applyIdentity = useCallback(
        async (resetThreads: boolean) => {
            const generation = ++identityGenerationRef.current;
            historyRequestRef.current += 1;
            sessionRequestRef.current += 1;

            setChat((prev) => ({
                ...prev,
                sessions: [],
                messages: [],
                activeTitle: "",
                processing: false,
                loadingHistory: false,
                sessionQuery: "",
            }));

            const storedId = readThreadId();
            try {
                const sessions = await getChatSessions();
                if (generation !== identityGenerationRef.current) return;
                const matched = storedId
                    ? sessions.find((session) => session.threadId === storedId)
                    : undefined;
                const active = matched ?? sessions[0];
                let threadId: string;
                if (active) {
                    threadId = active.threadId;
                } else if (!resetThreads && storedId) {
                    threadId = storedId;
                } else {
                    threadId = generateUUID();
                }
                if (threadId !== storedId) {
                    writeStorage(THREAD_STORAGE_KEY, threadId);
                }
                setChat((prev) => ({
                    ...prev,
                    sessions,
                    threadId,
                    activeTitle: active?.title ?? "",
                    messages: [],
                    loadingHistory: false,
                    processing: false,
                    sessionQuery: "",
                }));
                if (active) {
                    void loadHistory(threadId);
                }
            } catch (error) {
                if (generation !== identityGenerationRef.current) return;
                console.error("加载历史会话失败:", error);
                const threadId = !resetThreads && storedId ? storedId : generateUUID();
                if (threadId !== storedId) {
                    writeStorage(THREAD_STORAGE_KEY, threadId);
                }
                setChat((prev) => ({
                    ...prev,
                    sessions: [],
                    messages: [],
                    threadId,
                    activeTitle: "",
                    loadingHistory: false,
                    processing: false,
                    sessionQuery: "",
                }));
            }
        },
        [
            historyRequestRef,
            identityGenerationRef,
            loadHistory,
            readThreadId,
            sessionRequestRef,
            setChat,
        ]
    );

    const handleSelectSession = useCallback(
        (threadId: string) => {
            const state = chatRef.current;
            if (state.processing || state.threadId === threadId) return;
            const target = state.sessions.find((session) => session.threadId === threadId);
            writeStorage(THREAD_STORAGE_KEY, threadId);
            setChat((prev) => ({
                ...prev,
                threadId,
                activeTitle: target?.title ?? "",
                messages: [],
                loadingHistory: true,
            }));
            void loadHistory(threadId);
        },
        [chatRef, loadHistory, setChat]
    );

    const handleNewChat = useCallback(() => {
        const state = chatRef.current;
        if (state.processing) return;
        // 当前已经是未落库的空会话时不重复生成
        if (
            state.messages.length === 0 &&
            !state.sessions.some((session) => session.threadId === state.threadId)
        ) {
            return;
        }
        const newThreadId = generateUUID();
        writeStorage(THREAD_STORAGE_KEY, newThreadId);
        historyRequestRef.current += 1;
        setChat((prev) => ({
            ...prev,
            threadId: newThreadId,
            activeTitle: "",
            messages: [],
            loadingHistory: false,
        }));
    }, [chatRef, historyRequestRef, setChat]);

    const handleDeleteSession = useCallback(
        async (threadId: string) => {
            if (chatRef.current.processing) return;
            try {
                await deleteChatSession(threadId);
            } catch (error) {
                console.error("删除会话失败:", error);
                return;
            }
            const state = chatRef.current;
            const nextSessions = state.sessions.filter(
                (session) => session.threadId !== threadId
            );
            if (state.threadId !== threadId) {
                setChat((prev) => ({...prev, sessions: nextSessions}));
                void refreshSessions(state.sessionQuery);
                return;
            }
            const nextThread = [...nextSessions].sort((a, b) => b.updatedAt - a.updatedAt)[0];
            if (nextThread) {
                writeStorage(THREAD_STORAGE_KEY, nextThread.threadId);
                setChat((prev) => ({
                    ...prev,
                    sessions: nextSessions,
                    threadId: nextThread.threadId,
                    activeTitle: nextThread.title,
                    messages: [],
                    loadingHistory: true,
                }));
                void loadHistory(nextThread.threadId);
                void refreshSessions(state.sessionQuery);
                return;
            }
            const newThreadId = generateUUID();
            writeStorage(THREAD_STORAGE_KEY, newThreadId);
            historyRequestRef.current += 1;
            setChat((prev) => ({
                ...prev,
                sessions: nextSessions,
                threadId: newThreadId,
                activeTitle: "",
                messages: [],
                loadingHistory: false,
            }));
            void refreshSessions(state.sessionQuery);
        },
        [chatRef, historyRequestRef, loadHistory, refreshSessions, setChat]
    );

    const handleRenameSession = useCallback(
        async (threadId: string, title: string): Promise<RenameSessionResult> => {
            const normalized = title.trim();
            if (!normalized) {
                return {ok: false, error: "标题不能为空"};
            }
            if (normalized.length > RENAME_TITLE_MAX_LENGTH) {
                return {ok: false, error: "标题不能超过 60 个字"};
            }
            try {
                const updated: ChatSession = await renameChatSession(threadId, normalized);
                setChat((prev) => ({
                    ...prev,
                    sessions: prev.sessions.map((session) =>
                        session.threadId === threadId ? updated : session
                    ),
                    activeTitle:
                        prev.threadId === threadId ? updated.title : prev.activeTitle,
                }));
                void refreshSessions(chatRef.current.sessionQuery);
                return {ok: true};
            } catch (error) {
                console.error("重命名会话失败:", error);
                return {
                    ok: false,
                    error:
                        error instanceof Error ? error.message : "重命名会话失败，请稍后重试。",
                };
            }
        },
        [chatRef, refreshSessions, setChat]
    );

    return {
        loadHistory,
        refreshSessions,
        setSessionQuery,
        applyIdentity,
        handleSelectSession,
        handleNewChat,
        handleDeleteSession,
        handleRenameSession,
    };
}
