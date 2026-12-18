"use client";

/**
 * 聊天状态机：按 Agent 分会话，切换 Agent 时各自的消息、模型、thread_id 与处理状态互不干扰。
 */
import {useCallback, useEffect, useRef, useState} from "react";
import type {AgentKey, Message} from "@/types/chat";
import {AGENTS} from "@/lib/agents";
import {uploadImage, streamChat, getChatHistory, clearChatHistory} from "@/lib/api";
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
        }).id;

        const {threadId, selectedModel} = chatsRef.current[agent];

        try {
            await streamChat(
                text || config.defaultMessage,
                (chunk) => {
                    setChats((prev) => ({
                        ...prev,
                        [agent]: {
                            ...prev[agent],
                            messages: prev[agent].messages.map((msg) =>
                                msg.id === assistantId ? {...msg, content: msg.content + chunk} : msg
                            ),
                        },
                    }));
                },
                imageUrl,
                (error) => {
                    console.error("聊天失败:", error);
                    setChats((prev) => ({
                        ...prev,
                        [agent]: {
                            ...prev[agent],
                            messages: prev[agent].messages.map((msg) =>
                                msg.id === assistantId
                                    ? {
                                        ...msg,
                                        content: msg.content + `\n[错误]: ${error.message}`,
                                        streaming: false,
                                    }
                                    : msg
                            ),
                        },
                    }));
                },
                () => {
                    setChats((prev) => ({
                        ...prev,
                        [agent]: {
                            ...prev[agent],
                            messages: prev[agent].messages.map((msg) =>
                                msg.id === assistantId ? {...msg, streaming: false} : msg
                            ),
                        },
                    }));
                },
                threadId,
                selectedModel,
                agent
            );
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
