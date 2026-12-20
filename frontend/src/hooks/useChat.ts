"use client";

/**
 * 聊天状态机：按 Agent 分会话，历史会话列表以后端 /chat/sessions 为唯一数据源；
 * localStorage 只记录当前选中的 thread_id（失效时回退到服务端最新会话）。
 */
import {useCallback, useEffect, useRef, useState} from "react";
import {AGENTS} from "@/config/agents";
import {
    deleteChatSession,
    getChatHistory,
    getChatSessions,
    renameChatSession,
} from "@/services/chat";
import {uploadImage} from "@/services/images";
import {isAbortError} from "@/services/http";
import {loginAccount, logoutAccount, registerAccount} from "@/services/auth";
import {ensureIdentity} from "@/services/identity";
import type {AuthActionResult, AuthState} from "@/types/auth";
import type {ToolEndEvent, ToolStartEvent} from "@/services/events";
import {historyToMessages} from "@/utils/chat-history";
import {touchSession} from "@/utils/chat-sessions";
import {runAgentStream} from "@/services/stream";
import {readStorage, writeStorage} from "@/utils/storage";
import {generateUUID} from "@/utils/uuid";
import type {
    AgentKey,
    ChatSession,
    Message,
    MessageUsage,
    ProcessStep,
} from "@/types/chat";

interface ChatState {
    sessions: ChatSession[];
    messages: Message[];
    threadId: string;
    activeTitle: string;
    selectedModel: string;
    processing: boolean;
    loadingHistory: boolean;
    sessionQuery: string;
}

export interface RenameSessionResult {
    ok: boolean;
    error?: string;
}

const RENAME_TITLE_MAX_LENGTH = 60;

function emptyState(): ChatState {
    return {
        sessions: [],
        messages: [],
        threadId: "",
        activeTitle: "",
        selectedModel: "",
        processing: false,
        loadingHistory: false,
        sessionQuery: "",
    };
}

function assistantPlaceholder(agent: AgentKey): Omit<Message, "id" | "timestamp"> {
    return {
        role: "assistant",
        content: "",
        streaming: true,
        ...(agent === "genshin" ? {thinking: "", steps: []} : {}),
    };
}

function applyToolStart(message: Message, tool: ToolStartEvent): Message {
    const step: ProcessStep = {
        id: tool.id,
        name: tool.name,
        query: tool.query,
        status: "running",
    };
    return {...message, steps: [...(message.steps ?? []), step]};
}

function applyToolEnd(message: Message, tool: ToolEndEvent): Message {
    const steps = message.steps ?? [];
    const existing = steps.some((step) => step.id === tool.id);
    if (!existing) {
        return {
            ...message,
            steps: [
                ...steps,
                {
                    id: tool.id,
                    name: tool.name,
                    status: tool.status,
                    durationMs: tool.duration_ms,
                    summary: tool.summary,
                    sources: tool.sources,
                },
            ],
        };
    }
    return {
        ...message,
        steps: steps.map((step) =>
            step.id === tool.id
                ? {
                      ...step,
                      name: tool.name || step.name,
                      status: tool.status,
                      durationMs: tool.duration_ms,
                      summary: tool.summary,
                      sources: tool.sources,
                  }
                : step
        ),
    };
}

function finalizeStreaming(message: Message, error?: Error): Message {
    return {
        ...message,
        content: error ? `${message.content}\n[错误]: ${error.message}` : message.content,
        timestamp: error ? message.timestamp : Date.now(),
        streaming: false,
        steps: message.steps?.map((step) =>
            step.status === "running" ? {...step, status: error ? "error" : "done"} : step
        ),
    };
}

export function useChat() {
    const [activeAgent, setActiveAgent] = useState<AgentKey>("chef");
    const [auth, setAuth] = useState<AuthState>({authenticated: false, user: null});
    const [authReady, setAuthReady] = useState(false);
    const [authBusy, setAuthBusy] = useState(false);
    const [chats, setChats] = useState<Record<AgentKey, ChatState>>(() => ({
        chef: emptyState(),
        genshin: emptyState(),
    }));
    const messageIdCounter = useRef(0);
    const chatsRef = useRef(chats);
    chatsRef.current = chats;
    // 身份切换时递增，丢弃上一身份遗留的会话列表/历史请求结果。
    const identityGenerationRef = useRef(0);
    // 切换会话/新建/删除时递增，丢弃已过期的历史请求结果。
    const historyRequestRef = useRef<Record<AgentKey, number>>({chef: 0, genshin: 0});
    // 会话列表/搜索请求序号，防止慢请求覆盖新结果。
    const sessionRequestRef = useRef<Record<AgentKey, number>>({chef: 0, genshin: 0});
    // 每个 Agent 当前正在进行的流式请求控制器。
    const abortRef = useRef<Record<AgentKey, AbortController | null>>({
        chef: null,
        genshin: null,
    });

    const nextMessageId = useCallback((agent: AgentKey) => {
        messageIdCounter.current += 1;
        return `msg_${agent}_${messageIdCounter.current}_${Date.now()}`;
    }, []);

    const loadHistory = useCallback(async (agent: AgentKey, threadId: string) => {
        const requestId = ++historyRequestRef.current[agent];
        setChats((prev) => ({
            ...prev,
            [agent]: {...prev[agent], loadingHistory: true},
        }));
        try {
            const history = await getChatHistory(threadId, agent);
            if (requestId !== historyRequestRef.current[agent]) return;
            const messages = historyToMessages(agent, history ?? []);
            setChats((prev) => ({
                ...prev,
                [agent]: {...prev[agent], messages, loadingHistory: false},
            }));
            messageIdCounter.current = Math.max(messageIdCounter.current, messages.length);
        } catch (error) {
            console.error(`加载 ${AGENTS[agent].name} 历史消息失败:`, error);
            if (requestId === historyRequestRef.current[agent]) {
                setChats((prev) => ({
                    ...prev,
                    [agent]: {...prev[agent], loadingHistory: false},
                }));
            }
        }
    }, []);

    const refreshSessions = useCallback(async (agent: AgentKey, query?: string) => {
        const requestId = ++sessionRequestRef.current[agent];
        const keyword = (query ?? chatsRef.current[agent].sessionQuery).trim();
        try {
            const sessions = await getChatSessions(agent, keyword);
            if (requestId !== sessionRequestRef.current[agent]) return;
            setChats((prev) => {
                const state = prev[agent];
                const activeSession = sessions.find(
                    (session) => session.threadId === state.threadId
                );
                return {
                    ...prev,
                    [agent]: {
                        ...state,
                        sessions,
                        // 搜索过滤后当前会话可能不在列表里，保留它原来的标题
                        activeTitle: activeSession ? activeSession.title : state.activeTitle,
                    },
                };
            });
        } catch (error) {
            console.error(`刷新 ${AGENTS[agent].name} 会话列表失败:`, error);
        }
    }, []);

    const setSessionQuery = useCallback(
        (agent: AgentKey, query: string) => {
            setChats((prev) => ({
                ...prev,
                [agent]: {...prev[agent], sessionQuery: query},
            }));
            void refreshSessions(agent, query);
        },
        [refreshSessions]
    );

    // 按当前身份重新加载两个 Agent 的会话列表。
    // resetThreads=true 用于登录/注册/退出后：本机 localStorage 里的旧 thread_id
    // 可能属于上一个身份，若账号下没有匹配会话就换新 id，避免向他人会话发消息。
    const applyIdentity = useCallback(
        async (nextAuth: AuthState, resetThreads: boolean) => {
            const generation = ++identityGenerationRef.current;
            setAuth(nextAuth);
            historyRequestRef.current.chef += 1;
            historyRequestRef.current.genshin += 1;
            sessionRequestRef.current.chef += 1;
            sessionRequestRef.current.genshin += 1;
            const agentKeys = Object.keys(AGENTS) as AgentKey[];

            setChats((prev) => {
                const next = {...prev};
                for (const agent of agentKeys) {
                    next[agent] = {
                        ...prev[agent],
                        sessions: [],
                        messages: [],
                        activeTitle: "",
                        processing: false,
                        loadingHistory: false,
                        sessionQuery: "",
                    };
                }
                return next;
            });

            await Promise.all(
                agentKeys.map(async (agent) => {
                    const config = AGENTS[agent];
                    const storedId = readStorage(config.threadStorageKey);
                    try {
                        const sessions = await getChatSessions(agent);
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
                            writeStorage(config.threadStorageKey, threadId);
                        }
                        setChats((prev) => ({
                            ...prev,
                            [agent]: {
                                ...prev[agent],
                                sessions,
                                threadId,
                                activeTitle: active?.title ?? "",
                                messages: [],
                                loadingHistory: false,
                                processing: false,
                                sessionQuery: "",
                            },
                        }));
                        if (active) {
                            void loadHistory(agent, threadId);
                        }
                    } catch (error) {
                        if (generation !== identityGenerationRef.current) return;
                        console.error(`加载 ${config.name} 历史会话失败:`, error);
                        const threadId =
                            !resetThreads && storedId ? storedId : generateUUID();
                        if (threadId !== storedId) {
                            writeStorage(config.threadStorageKey, threadId);
                        }
                        setChats((prev) => ({
                            ...prev,
                            [agent]: {
                                ...prev[agent],
                                sessions: [],
                                messages: [],
                                threadId,
                                activeTitle: "",
                                loadingHistory: false,
                                processing: false,
                                sessionQuery: "",
                            },
                        }));
                    }
                })
            );
        },
        [loadHistory]
    );

    // 首次挂载：先建立/恢复身份 Cookie，再按当前身份拉取会话列表；
    // 游客保留本机上次选中的 thread_id（即使尚未落库），失效时回退到服务端最新会话。
    useEffect(() => {
        let cancelled = false;

        const initAgents = async () => {
            const state = await ensureIdentity();
            if (cancelled) return;
            await applyIdentity(state, false);
            if (!cancelled) setAuthReady(true);
        };

        void initAgents();

        return () => {
            cancelled = true;
        };
    }, [applyIdentity]);

    const isAnyProcessing = useCallback(() => {
        const state = chatsRef.current;
        return state.chef.processing || state.genshin.processing;
    }, []);

    const handleLogin = useCallback(
        async (username: string, password: string): Promise<AuthActionResult> => {
            if (isAnyProcessing()) {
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
        [applyIdentity, isAnyProcessing]
    );

    const handleRegister = useCallback(
        async (username: string, password: string): Promise<AuthActionResult> => {
            if (isAnyProcessing()) {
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
        [applyIdentity, isAnyProcessing]
    );

    const handleLogout = useCallback(async (): Promise<AuthActionResult> => {
        if (isAnyProcessing()) {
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
    }, [applyIdentity, isAnyProcessing]);

    const addMessage = useCallback(
        (agent: AgentKey, message: Omit<Message, "id" | "timestamp">) => {
            const newMessage: Message = {
                ...message,
                id: nextMessageId(agent),
                timestamp: Date.now(),
            };
            setChats((prev) => ({
                ...prev,
                [agent]: {...prev[agent], messages: [...prev[agent].messages, newMessage]},
            }));
            return newMessage;
        },
        [nextMessageId]
    );

    const updateAssistantMessage = useCallback(
        (agent: AgentKey, assistantId: string, patch: (message: Message) => Message) => {
            setChats((prev) => ({
                ...prev,
                [agent]: {
                    ...prev[agent],
                    messages: prev[agent].messages.map((message) =>
                        message.id === assistantId ? patch(message) : message
                    ),
                },
            }));
        },
        []
    );

    const buildStreamHandlers = useCallback(
        (agent: AgentKey, assistantId: string, controller: AbortController) => {
            const update = (patch: (message: Message) => Message) =>
                updateAssistantMessage(agent, assistantId, patch);
            return {
                onText: (delta: string) =>
                    update((message) => ({...message, content: message.content + delta})),
                onThinking: (delta: string) =>
                    update((message) => ({
                        ...message,
                        thinking: (message.thinking ?? "") + delta,
                    })),
                onUsage: (usage: MessageUsage) => update((message) => ({...message, usage})),
                onToolStart: (tool: ToolStartEvent) =>
                    update((message) => applyToolStart(message, tool)),
                onToolEnd: (tool: ToolEndEvent) =>
                    update((message) => applyToolEnd(message, tool)),
                onFinish: (error?: Error) => {
                    if (controller.signal.aborted) return;
                    if (error) console.error(`聊天失败 (${agent}):`, error);
                    update((message) => finalizeStreaming(message, error));
                },
            };
        },
        [updateAssistantMessage]
    );

    const touchSessionEntry = useCallback(
        (agent: AgentKey, threadId: string, text: string) => {
            setChats((prev) => {
                const state = prev[agent];
                if (state.threadId !== threadId) return prev;
                // 搜索状态下列表来自后端过滤结果，不做乐观插入，回答结束后按当前 query 校准
                if (state.sessionQuery.trim()) return prev;
                const sessions = touchSession(
                    state.sessions,
                    threadId,
                    text,
                    AGENTS[agent].newChatLabel
                );
                const touched = sessions.find((session) => session.threadId === threadId);
                return {
                    ...prev,
                    [agent]: {
                        ...state,
                        sessions,
                        activeTitle: touched?.title ?? state.activeTitle,
                    },
                };
            });
        },
        []
    );

    const setSelectedModel = useCallback((agent: AgentKey, model: string) => {
        setChats((prev) => ({...prev, [agent]: {...prev[agent], selectedModel: model}}));
    }, []);

    const switchAgent = useCallback((agent: AgentKey) => {
        setActiveAgent(agent);
    }, []);

    const handleSelectSession = useCallback(
        (agent: AgentKey, threadId: string) => {
            const state = chatsRef.current[agent];
            if (state.processing || state.threadId === threadId) return;
            const target = state.sessions.find((session) => session.threadId === threadId);
            writeStorage(AGENTS[agent].threadStorageKey, threadId);
            setChats((prev) => ({
                ...prev,
                [agent]: {
                    ...prev[agent],
                    threadId,
                    activeTitle: target?.title ?? "",
                    messages: [],
                    loadingHistory: true,
                },
            }));
            void loadHistory(agent, threadId);
        },
        [loadHistory]
    );

    const handleNewChat = useCallback((agent: AgentKey) => {
        const state = chatsRef.current[agent];
        if (state.processing) return;
        // 当前已经是未落库的空会话时不重复生成
        if (
            state.messages.length === 0 &&
            !state.sessions.some((session) => session.threadId === state.threadId)
        ) {
            return;
        }
        const newThreadId = generateUUID();
        writeStorage(AGENTS[agent].threadStorageKey, newThreadId);
        historyRequestRef.current[agent] += 1;
        setChats((prev) => ({
            ...prev,
            [agent]: {
                ...prev[agent],
                threadId: newThreadId,
                activeTitle: "",
                messages: [],
                loadingHistory: false,
            },
        }));
    }, []);

    const handleDeleteSession = useCallback(
        async (agent: AgentKey, threadId: string) => {
            if (chatsRef.current[agent].processing) return;
            try {
                await deleteChatSession(threadId, agent);
            } catch (error) {
                console.error("删除会话失败:", error);
                return;
            }
            const state = chatsRef.current[agent];
            const nextSessions = state.sessions.filter(
                (session) => session.threadId !== threadId
            );
            if (state.threadId !== threadId) {
                setChats((prev) => ({
                    ...prev,
                    [agent]: {...prev[agent], sessions: nextSessions},
                }));
                void refreshSessions(agent, state.sessionQuery);
                return;
            }
            const nextThread = [...nextSessions].sort((a, b) => b.updatedAt - a.updatedAt)[0];
            if (nextThread) {
                writeStorage(AGENTS[agent].threadStorageKey, nextThread.threadId);
                setChats((prev) => ({
                    ...prev,
                    [agent]: {
                        ...prev[agent],
                        sessions: nextSessions,
                        threadId: nextThread.threadId,
                        activeTitle: nextThread.title,
                        messages: [],
                        loadingHistory: true,
                    },
                }));
                void loadHistory(agent, nextThread.threadId);
                void refreshSessions(agent, state.sessionQuery);
                return;
            }
            const newThreadId = generateUUID();
            writeStorage(AGENTS[agent].threadStorageKey, newThreadId);
            historyRequestRef.current[agent] += 1;
            setChats((prev) => ({
                ...prev,
                [agent]: {
                    ...prev[agent],
                    sessions: nextSessions,
                    threadId: newThreadId,
                    activeTitle: "",
                    messages: [],
                    loadingHistory: false,
                },
            }));
            void refreshSessions(agent, state.sessionQuery);
        },
        [loadHistory, refreshSessions]
    );

    const handleRenameSession = useCallback(
        async (
            agent: AgentKey,
            threadId: string,
            title: string
        ): Promise<RenameSessionResult> => {
            const normalized = title.trim();
            if (!normalized) {
                return {ok: false, error: "标题不能为空"};
            }
            if (normalized.length > RENAME_TITLE_MAX_LENGTH) {
                return {ok: false, error: "标题不能超过 60 个字"};
            }
            try {
                const updated = await renameChatSession(threadId, normalized, agent);
                setChats((prev) => ({
                    ...prev,
                    [agent]: {
                        ...prev[agent],
                        sessions: prev[agent].sessions.map((session) =>
                            session.threadId === threadId ? updated : session
                        ),
                        activeTitle:
                            prev[agent].threadId === threadId
                                ? updated.title
                                : prev[agent].activeTitle,
                    },
                }));
                void refreshSessions(agent, chatsRef.current[agent].sessionQuery);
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
        [refreshSessions]
    );

    const stopGeneration = useCallback((agent: AgentKey) => {
        const controller = abortRef.current[agent];
        if (!controller) return;
        abortRef.current[agent] = null;
        controller.abort();
        setChats((prev) => ({
            ...prev,
            [agent]: {
                ...prev[agent],
                processing: false,
                messages: prev[agent].messages.map((message) =>
                    message.streaming
                        ? {
                              ...message,
                              streaming: false,
                              stopped: true,
                              steps: message.steps?.map((step) =>
                                  step.status === "running"
                                      ? {...step, status: "cancelled"}
                                      : step
                              ),
                          }
                        : message
                ),
            },
        }));
    }, []);

    const handleSend = useCallback(
        async (agent: AgentKey, text: string, file?: File) => {
            if (chatsRef.current[agent].processing) return;

            const config = AGENTS[agent];
            const {threadId, selectedModel} = chatsRef.current[agent];
            if (!threadId) return;

            const trimmedText = text.trim();
            // 只有私厨支持上传食材图片；原神忽略 file 参数
            const uploadFile = agent === "chef" && config.uploadLabel ? file : undefined;
            if (!trimmedText && !uploadFile) return;

            const displayText = trimmedText || "上传了一张食材图片";
            const prompt = trimmedText || config.defaultMessage;

            const controller = new AbortController();
            abortRef.current[agent] = controller;
            setChats((prev) => ({...prev, [agent]: {...prev[agent], processing: true}}));

            try {
                let imageUrl: string | undefined;
                if (uploadFile) {
                    try {
                        imageUrl = await uploadImage(uploadFile, agent, controller.signal);
                    } catch (error) {
                        if (controller.signal.aborted || isAbortError(error)) return;
                        console.error("图片上传失败:", error);
                        addMessage(agent, {
                            role: "assistant",
                            content:
                                error instanceof Error
                                    ? error.message
                                    : "图片上传失败，请稍后重试。",
                        });
                        return;
                    }
                }
                if (controller.signal.aborted) return;

                touchSessionEntry(agent, threadId, prompt);
                addMessage(agent, {role: "user", content: displayText, imageUrl});
                const assistantId = addMessage(agent, assistantPlaceholder(agent)).id;

                await runAgentStream({
                    agent,
                    prompt,
                    imageUrl,
                    threadId,
                    model: selectedModel,
                    signal: controller.signal,
                    handlers: buildStreamHandlers(agent, assistantId, controller),
                });
            } finally {
                if (abortRef.current[agent] === controller) {
                    abortRef.current[agent] = null;
                    setChats((prev) => ({
                        ...prev,
                        [agent]: {...prev[agent], processing: false},
                    }));
                }
                // 后端在流式请求开始时写入/更新会话摘要，回答结束后按服务端列表校准。
                void refreshSessions(agent);
            }
        },
        [addMessage, buildStreamHandlers, refreshSessions, touchSessionEntry]
    );

    const handleRegenerate = useCallback(
        async (agent: AgentKey) => {
            const state = chatsRef.current[agent];
            // 本轮只对接原神重新生成接口
            if (state.processing || agent !== "genshin") return;
            const {threadId, selectedModel, messages} = state;
            if (!threadId || messages.length === 0) return;

            const targetIndex = messages.length - 1;
            const target = messages[targetIndex];
            if (target.role !== "assistant") return;
            const hasUserQuestion = messages
                .slice(0, targetIndex)
                .some((message) => message.role === "user");
            if (!hasUserQuestion) return;

            const controller = new AbortController();
            abortRef.current[agent] = controller;

            const assistantId = nextMessageId(agent);
            setChats((prev) => {
                const list = prev[agent].messages;
                const index = list.findIndex((message) => message.id === target.id);
                const nextMessages =
                    index >= 0
                        ? list.map((message, i) =>
                              i === index
                                  ? {
                                        ...assistantPlaceholder(agent),
                                        id: assistantId,
                                        timestamp: Date.now(),
                                    }
                                  : message
                          )
                        : list;
                return {
                    ...prev,
                    [agent]: {...prev[agent], messages: nextMessages, processing: true},
                };
            });

            try {
                await runAgentStream({
                    agent,
                    prompt: "",
                    threadId,
                    model: selectedModel,
                    regenerate: true,
                    signal: controller.signal,
                    handlers: buildStreamHandlers(agent, assistantId, controller),
                });
            } finally {
                if (abortRef.current[agent] === controller) {
                    abortRef.current[agent] = null;
                    setChats((prev) => ({
                        ...prev,
                        [agent]: {...prev[agent], processing: false},
                    }));
                }
                void refreshSessions(agent);
            }
        },
        [buildStreamHandlers, nextMessageId, refreshSessions]
    );

    const current = chats[activeAgent];

    return {
        activeAgent,
        setActiveAgent: switchAgent,
        agents: AGENTS,
        sessions: current.sessions,
        messages: current.messages,
        activeTitle: current.activeTitle,
        processing: current.processing,
        loadingHistory: current.loadingHistory,
        selectedModel: current.selectedModel,
        sessionQuery: current.sessionQuery,
        threadId: current.threadId,
        account: auth.user,
        authenticated: auth.authenticated,
        authReady,
        authBusy,
        setSelectedModel,
        setSessionQuery,
        handleSend,
        handleNewChat,
        handleSelectSession,
        handleDeleteSession,
        handleRenameSession,
        handleRegenerate,
        stopGeneration,
        handleLogin,
        handleRegister,
        handleLogout,
    };
}
