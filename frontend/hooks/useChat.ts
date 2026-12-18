"use client";

/**
 * 聊天状态机：按 Agent 分会话，切换 Agent 时各自的消息、模型、thread_id 与处理状态互不干扰。
 */
import {useCallback, useEffect, useRef, useState} from "react";
import type {AgentKey, Message, MessageUsage, ProcessStep} from "@/types/chat";
import {AGENTS} from "@/lib/agents";
import {uploadImage, streamChat, streamChatEvents, getChatHistory, clearChatHistory} from "@/lib/api";
import type {ChatHistoryUsage} from "@/lib/api";
import {generateUUID} from "@/lib/utils";

interface ChatState {
    messages: Message[];
    threadId: string;
    selectedModel: string;
    processing: boolean;
}

function emptyState(): ChatState {
    return {messages: [], threadId: "", selectedModel: "", processing: false};
}

function parseHistoryUsage(raw: ChatHistoryUsage | undefined): MessageUsage | undefined {
    if (!raw) return undefined;
    const tokenCount = (value: unknown) =>
        typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.round(value) : 0;
    const inputTokens = tokenCount(raw.input_tokens);
    const outputTokens = tokenCount(raw.output_tokens);
    const totalTokens = tokenCount(raw.total_tokens) || inputTokens + outputTokens;
    if (inputTokens === 0 && outputTokens === 0 && totalTokens === 0) return undefined;
    return {
        inputTokens,
        outputTokens,
        totalTokens,
        reasoningTokens: tokenCount(raw.reasoning_tokens),
        calls: Math.max(1, tokenCount(raw.calls)),
    };
}

export function useChat() {
    const [activeAgent, setActiveAgent] = useState<AgentKey>("chef");
    const [chats, setChats] = useState<Record<AgentKey, ChatState>>(() => ({
        chef: emptyState(),
        genshin: emptyState(),
    }));
    const messageIdCounter = useRef(0);
    // 内容始终指向最新 chats，供事件回调读取而不必依赖闭包快照。
    const chatsRef = useRef(chats);
    chatsRef.current = chats;

    // 读取/生成某个 Agent 的 thread_id，并把旧的 thread_id 迁移给 chef。
    const initThread = useCallback((agent: AgentKey): string => {
        const config = AGENTS[agent];
        let id = localStorage.getItem(config.threadStorageKey);
        if (!id) {
            if (agent === "chef") {
                const legacy = localStorage.getItem("thread_id");
                if (legacy) {
                    id = legacy;
                    localStorage.removeItem("thread_id");
                }
            }
            if (!id) id = generateUUID();
            localStorage.setItem(config.threadStorageKey, id);
        }
        return id;
    }, []);

    const loadHistory = useCallback(async (agent: AgentKey, id: string) => {
        try {
            const history = await getChatHistory(id, agent);
            if (!history || history.length === 0) return;
            const loaded: Message[] = history.map((msg, index) => {
                let content = "";
                let imageUrl: string | undefined;
                if (typeof msg.content === "string") {
                    content = msg.content;
                } else if (Array.isArray(msg.content)) {
                    const parts = msg.content as { type: string; text?: string; url?: string }[];
                    for (const part of parts) {
                        if (part.type === "text" && part.text) content += part.text;
                        else if (part.type === "image" && part.url) imageUrl = part.url;
                    }
                }
                return {
                    id: `history_${agent}_${index}_${Date.now()}`,
                    role: msg.role as "user" | "assistant",
                    content,
                    imageUrl,
                    timestamp: Date.now() - (history.length - index) * 1000,
                    thinking: typeof msg.thinking === "string" ? msg.thinking : undefined,
                    steps: Array.isArray(msg.steps) ? msg.steps : undefined,
                    usage: parseHistoryUsage(msg.usage),
                };
            });
            setChats((prev) => ({
                ...prev,
                [agent]: {...prev[agent], messages: loaded},
            }));
            messageIdCounter.current = Math.max(messageIdCounter.current, loaded.length);
        } catch (error) {
            console.error(`加载 ${AGENTS[agent].name} 历史消息失败:`, error);
        }
    }, []);

    // 首次挂载：为每个 Agent 初始化 thread_id 并加载历史。
    useEffect(() => {
        (Object.keys(AGENTS) as AgentKey[]).forEach((key) => {
            const id = initThread(key);
            setChats((prev) => ({...prev, [key]: {...prev[key], threadId: id}}));
            void loadHistory(key, id);
        });
    }, [initThread, loadHistory]);

    const addMessage = useCallback((agent: AgentKey, message: Omit<Message, "id" | "timestamp">) => {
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
    }, []);

    const setSelectedModel = useCallback((agent: AgentKey, model: string) => {
        setChats((prev) => ({...prev, [agent]: {...prev[agent], selectedModel: model}}));
    }, []);

    const handleNewChat = useCallback(async (agent: AgentKey) => {
        const threadId = chatsRef.current[agent].threadId;
        if (threadId) {
            try {
                await clearChatHistory(threadId, agent);
            } catch (error) {
                console.error("清空历史失败:", error);
            }
        }
        const newThreadId = generateUUID();
        localStorage.setItem(AGENTS[agent].threadStorageKey, newThreadId);
        setChats((prev) => ({
            ...prev,
            [agent]: {...prev[agent], threadId: newThreadId, messages: []},
        }));
    }, []);

    const handleSend = useCallback(async (agent: AgentKey, text: string, file?: File) => {
        if (chatsRef.current[agent].processing) return;

        const config = AGENTS[agent];
        let imageUrl: string | undefined;
        if (file) {
            try {
                imageUrl = await uploadImage(file, agent);
            } catch (error) {
                console.error("图片上传失败:", error);
                addMessage(agent, {
                    role: "assistant",
                    content: error instanceof Error ? error.message : "图片上传失败，请稍后重试。",
                });
                return;
            }
        }

        addMessage(agent, {
            role: "user",
            content: text || (agent === "chef" ? "上传了一张食材图片" : "上传了一张图片"),
            imageUrl,
        });

        setChats((prev) => ({...prev, [agent]: {...prev[agent], processing: true}}));

        const assistantId = addMessage(agent, {
            role: "assistant",
            content: "",
            streaming: true,
            ...(agent === "genshin" ? {thinking: "", steps: []} : {}),
        }).id;

        const {threadId, selectedModel} = chatsRef.current[agent];

        const updateAssistant = (patch: (msg: Message) => Message) => {
            setChats((prev) => ({
                ...prev,
                [agent]: {
                    ...prev[agent],
                    messages: prev[agent].messages.map((msg) =>
                        msg.id === assistantId ? patch(msg) : msg
                    ),
                },
            }));
        };

        const appendContent = (chunk: string) => {
            updateAssistant((msg) => ({...msg, content: msg.content + chunk}));
        };

        const stopStreaming = (error?: Error) => {
            if (error) console.error("聊天失败:", error);
            updateAssistant((msg) => ({
                ...msg,
                content: error ? msg.content + `\n[错误]: ${error.message}` : msg.content,
                streaming: false,
                steps:
                    agent === "genshin"
                        ? (msg.steps ?? []).map((step) =>
                              step.status === "running"
                                  ? {...step, status: error ? "error" : "done"}
                                  : step
                          )
                        : msg.steps,
            }));
        };

        try {
            if (agent === "genshin") {
                await streamChatEvents(
                    text || config.defaultMessage,
                    {
                        onThinking: (delta) => {
                            updateAssistant((msg) => ({
                                ...msg,
                                thinking: (msg.thinking ?? "") + delta,
                            }));
                        },
                        onText: appendContent,
                        onUsage: (usage) => {
                            // usage 已由后端按回合内多次模型调用累计，这里直接替换避免重复相加
                            updateAssistant((msg) => ({...msg, usage}));
                        },
                        onToolStart: (tool) => {
                            const newStep: ProcessStep = {
                                id: tool.id,
                                name: tool.name,
                                query: tool.query,
                                status: "running",
                            };
                            updateAssistant((msg) => ({
                                ...msg,
                                steps: [...(msg.steps ?? []), newStep],
                            }));
                        },
                        onToolEnd: (tool) => {
                            updateAssistant((msg) => {
                                const steps = msg.steps ?? [];
                                const exists = steps.some((step) => step.id === tool.id);
                                if (!exists) {
                                    return {
                                        ...msg,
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
                                    ...msg,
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
                            });
                        },
                        onDone: () => stopStreaming(),
                        onError: (error) => stopStreaming(error),
                    },
                    imageUrl,
                    threadId,
                    selectedModel,
                    agent
                );
            } else {
                await streamChat(
                    text || config.defaultMessage,
                    appendContent,
                    imageUrl,
                    (error) => stopStreaming(error),
                    () => stopStreaming(),
                    threadId,
                    selectedModel,
                    agent
                );
            }
        } finally {
            setChats((prev) => ({...prev, [agent]: {...prev[agent], processing: false}}));
        }
    }, [addMessage]);

    const current = chats[activeAgent];

    return {
        activeAgent,
        setActiveAgent,
        agents: AGENTS,
        messages: current.messages,
        processing: current.processing,
        selectedModel: current.selectedModel,
        threadId: current.threadId,
        setSelectedModel,
        handleSend,
        handleNewChat,
    };
}
