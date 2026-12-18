"use client";

/**
 * 聊天状态机：按 Agent 分会话，各自维护历史会话、消息、模型与处理状态。
 * 新建会话时保留旧会话；消息正文按 thread_id 存在后端，切换时按需加载。
 */
import {useCallback, useEffect, useRef, useState} from "react";
import {AGENTS} from "@/config/agents";
import {clearChatHistory, getChatHistory} from "@/services/chat";
import {uploadImage} from "@/services/images";
import type {ToolEndEvent, ToolStartEvent} from "@/services/events";
import {historyToMessages} from "@/utils/chat-history";
import {
    mergeHistorySession,
    readSessions,
    saveSessions,
    touchSession,
} from "@/utils/chat-sessions";
import {runAgentStream} from "@/services/stream";
import {readStorage, removeStorage, writeStorage} from "@/utils/storage";
import {generateUUID} from "@/utils/uuid";
import type {AgentKey, ChatSession, Message, ProcessStep} from "@/types/chat";

interface ChatState {
    sessions: ChatSession[];
    messages: Message[];
    threadId: string;
    selectedModel: string;
    processing: boolean;
    loadingHistory: boolean;
}

function emptyState(): ChatState {
    return {
        sessions: [],
        messages: [],
        threadId: "",
        selectedModel: "",
        processing: false,
        loadingHistory: false,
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
        streaming: false,
        steps: message.steps?.map((step) =>
            step.status === "running" ? {...step, status: error ? "error" : "done"} : step
        ),
    };
}

export function useChat() {
    const [activeAgent, setActiveAgent] = useState<AgentKey>("chef");
    const [chats, setChats] = useState<Record<AgentKey, ChatState>>(() => ({
        chef: emptyState(),
        genshin: emptyState(),
    }));
    const messageIdCounter = useRef(0);
    const chatsRef = useRef(chats);
    chatsRef.current = chats;
    // 切换会话/新建/删除时递增，丢弃已过期的历史请求结果。
    const historyRequestRef = useRef<Record<AgentKey, number>>({chef: 0, genshin: 0});

    // 读取/生成某个 Agent 的 thread_id，并把旧的 thread_id 迁移给 chef。
    const initThread = useCallback((agent: AgentKey): string => {
        const config = AGENTS[agent];
        let id = readStorage(config.threadStorageKey);
        if (!id) {
            if (agent === "chef") {
                const legacy = readStorage("thread_id");
                if (legacy) {
                    id = legacy;
                    removeStorage("thread_id");
                }
            }
            if (!id) id = generateUUID();
            writeStorage(config.threadStorageKey, id);
        }
        return id;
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
            setChats((prev) => {
                const state = prev[agent];
                const sessions = mergeHistorySession(state.sessions, agent, threadId, messages);
                if (sessions !== state.sessions) {
                    saveSessions(agent, sessions);
                }
                return {
                    ...prev,
                    [agent]: {...state, messages, loadingHistory: false, sessions},
                };
            });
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

    // 首次挂载：读取每个 Agent 的历史会话索引，并加载当前会话。
    useEffect(() => {
        (Object.keys(AGENTS) as AgentKey[]).forEach((key) => {
            const sessions = readSessions(key);
            const id = initThread(key);
            setChats((prev) => ({
                ...prev,
                [key]: {...prev[key], threadId: id, sessions},
            }));
            void loadHistory(key, id);
        });
    }, [initThread, loadHistory]);

    const addMessage = useCallback(
        (agent: AgentKey, message: Omit<Message, "id" | "timestamp">) => {
            messageIdCounter.current += 1;
            const newMessage: Message = {
                ...message,
                id: `msg_${agent}_${messageIdCounter.current}_${Date.now()}`,
                timestamp: Date.now(),
            };
            setChats((prev) => ({
                ...prev,
                [agent]: {...prev[agent], messages: [...prev[agent].messages, newMessage]},
            }));
            return newMessage;
        },
        []
    );

    const touchSessionEntry = useCallback(
        (agent: AgentKey, threadId: string, text: string) => {
            setChats((prev) => {
                const state = prev[agent];
                if (state.threadId !== threadId) return prev;
                const sessions = touchSession(state.sessions, agent, threadId, text);
                saveSessions(agent, sessions);
                return {...prev, [agent]: {...state, sessions}};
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
            writeStorage(AGENTS[agent].threadStorageKey, threadId);
            setChats((prev) => ({
                ...prev,
                [agent]: {...prev[agent], threadId, messages: [], loadingHistory: true},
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
                messages: [],
                loadingHistory: false,
            },
        }));
    }, []);

    const handleDeleteSession = useCallback(
        (agent: AgentKey, threadId: string) => {
            const state = chatsRef.current[agent];
            if (state.processing) return;
            const nextSessions = state.sessions.filter((session) => session.threadId !== threadId);
            saveSessions(agent, nextSessions);
            void clearChatHistory(threadId, agent).catch((error) => {
                console.error("删除会话历史失败:", error);
            });
            if (state.threadId !== threadId) {
                setChats((prev) => ({
                    ...prev,
                    [agent]: {...prev[agent], sessions: nextSessions},
                }));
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
                        messages: [],
                        loadingHistory: true,
                    },
                }));
                void loadHistory(agent, nextThread.threadId);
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
                    messages: [],
                    loadingHistory: false,
                },
            }));
        },
        [loadHistory]
    );

    const handleSend = useCallback(
        async (agent: AgentKey, text: string, file?: File) => {
            if (chatsRef.current[agent].processing) return;

            const config = AGENTS[agent];
            const {threadId, selectedModel} = chatsRef.current[agent];
            if (!threadId) return;

            const displayText = text || (agent === "chef" ? "上传了一张食材图片" : "上传了一张图片");
            const prompt = text || config.defaultMessage;

            setChats((prev) => ({...prev, [agent]: {...prev[agent], processing: true}}));

            try {
                let imageUrl: string | undefined;
                if (file) {
                    try {
                        imageUrl = await uploadImage(file, agent);
                    } catch (error) {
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

                touchSessionEntry(agent, threadId, displayText);
                addMessage(agent, {role: "user", content: displayText, imageUrl});
                const assistantId = addMessage(agent, assistantPlaceholder(agent)).id;

                const updateAssistant = (patch: (message: Message) => Message) => {
                    setChats((prev) => ({
                        ...prev,
                        [agent]: {
                            ...prev[agent],
                            messages: prev[agent].messages.map((message) =>
                                message.id === assistantId ? patch(message) : message
                            ),
                        },
                    }));
                };

                await runAgentStream({
                    agent,
                    prompt,
                    imageUrl,
                    threadId,
                    model: selectedModel,
                    handlers: {
                        onText: (delta) =>
                            updateAssistant((message) => ({
                                ...message,
                                content: message.content + delta,
                            })),
                        onThinking: (delta) =>
                            updateAssistant((message) => ({
                                ...message,
                                thinking: (message.thinking ?? "") + delta,
                            })),
                        onUsage: (usage) => updateAssistant((message) => ({...message, usage})),
                        onToolStart: (tool) => updateAssistant((message) => applyToolStart(message, tool)),
                        onToolEnd: (tool) => updateAssistant((message) => applyToolEnd(message, tool)),
                        onFinish: (error) => {
                            if (error) console.error(`聊天失败 (${agent}):`, error);
                            updateAssistant((message) => finalizeStreaming(message, error));
                        },
                    },
                });
            } finally {
                setChats((prev) => ({
                    ...prev,
                    [agent]: {...prev[agent], processing: false},
                }));
            }
        },
        [addMessage, touchSessionEntry]
    );

    const current = chats[activeAgent];

    return {
        activeAgent,
        setActiveAgent: switchAgent,
        agents: AGENTS,
        sessions: current.sessions,
        messages: current.messages,
        processing: current.processing,
        loadingHistory: current.loadingHistory,
        selectedModel: current.selectedModel,
        threadId: current.threadId,
        setSelectedModel,
        handleSend,
        handleNewChat,
        handleSelectSession,
        handleDeleteSession,
    };
}
