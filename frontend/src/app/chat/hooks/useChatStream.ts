"use client";

/**
 * 消息流：发送、停止、重新生成与流式事件 handlers。
 * 只操作消息维度状态与 abort 控制器；会话列表刷新通过传入回调完成。
 */
import {useCallback} from "react";
import {AGENTS, isAgentKey} from "@/config/agents";
import {uploadImage} from "@/services/images";
import {isAbortError} from "@/services/http";
import {runAgentStream} from "@/app/chat/services/stream";
import type {ThoughtGroupEvent, ToolEndEvent, ToolStartEvent} from "@/app/chat/services/events";
import {touchSession} from "@/app/chat/utils/chatSessions";
import {DEEP_THINKING_STORAGE_KEY} from "@/app/chat/hooks/useChatStore";
import {writeStorage} from "@/utils/storage";
import {
    applyThoughtGroup,
    applyToolEnd,
    applyToolStart,
    assistantPlaceholder,
    finalizeStreaming,
} from "@/app/chat/utils/chatMessage";
import type {ChatStore} from "@/app/chat/hooks/useChatStore";
import type {AgentKey, Message, MessageUsage} from "@/types/chat";

interface UseChatStreamParams {
    store: ChatStore;
    activeAgent: AgentKey;
    refreshSessions: () => Promise<void>;
}

export function useChatStream({store, activeAgent, refreshSessions}: UseChatStreamParams) {
    const {setChat, chatRef, abortRef, messageIdCounterRef} = store;

    const nextMessageId = useCallback(
        (agent: AgentKey) => {
            messageIdCounterRef.current += 1;
            return `msg_${agent}_${messageIdCounterRef.current}_${Date.now()}`;
        },
        [messageIdCounterRef]
    );

    const addMessage = useCallback(
        (agent: AgentKey, message: Omit<Message, "id" | "timestamp">) => {
            const newMessage: Message = {
                ...message,
                agent,
                id: nextMessageId(agent),
                timestamp: Date.now(),
            };
            setChat((prev) => ({...prev, messages: [...prev.messages, newMessage]}));
            return newMessage;
        },
        [nextMessageId, setChat]
    );

    const updateAssistantMessage = useCallback(
        (assistantId: string, patch: (message: Message) => Message) => {
            setChat((prev) => ({
                ...prev,
                messages: prev.messages.map((message) =>
                    message.id === assistantId ? patch(message) : message
                ),
            }));
        },
        [setChat]
    );

    const buildStreamHandlers = useCallback(
        (agent: AgentKey, assistantId: string, controller: AbortController) => {
            const update = (patch: (message: Message) => Message) =>
                updateAssistantMessage(assistantId, patch);
            return {
                onReset: () =>
                    update((message) => ({...message, content: "", thinking: ""})),
                onText: (delta: string) =>
                    update((message) => ({...message, content: message.content + delta})),
                onThinking: (delta: string) =>
                    update((message) => ({
                        ...message,
                        thinking: (message.thinking ?? "") + delta,
                    })),
                onThoughtGroup: (group: ThoughtGroupEvent) =>
                    update((message) => applyThoughtGroup(message, group)),
                onUsage: (usage: MessageUsage) => update((message) => ({...message, usage})),
                onToolStart: (tool: ToolStartEvent) =>
                    update((message) => applyToolStart(message, tool)),
                onToolEnd: (tool: ToolEndEvent) =>
                    update((message) => applyToolEnd(message, tool)),
                onFinish: (error?: Error, model?: string) => {
                    if (controller.signal.aborted) return;
                    if (error) console.error(`聊天失败 (${agent}):`, error);
                    update((message) => finalizeStreaming(message, error));
                    if (model) update((message) => ({...message, model}));
                },
            };
        },
        [updateAssistantMessage]
    );

    const touchSessionEntry = useCallback(
        (threadId: string, text: string) => {
            setChat((prev) => {
                if (prev.threadId !== threadId) return prev;
                // 搜索状态下列表来自后端过滤结果，不做乐观插入，回答结束后按当前 query 校准
                if (prev.sessionQuery.trim()) return prev;
                const sessions = touchSession(
                    prev.sessions,
                    threadId,
                    text,
                    AGENTS[activeAgent].newChatLabel
                );
                const touched = sessions.find((session) => session.threadId === threadId);
                return {
                    ...prev,
                    sessions,
                    activeTitle: touched?.title ?? prev.activeTitle,
                };
            });
        },
        [activeAgent, setChat]
    );

    const setSelectedModel = useCallback(
        (model: string) => {
            setChat((prev) => ({...prev, selectedModel: model}));
        },
        [setChat]
    );

    const setDeepThinking = useCallback(
        (enabled: boolean) => {
            writeStorage(DEEP_THINKING_STORAGE_KEY, enabled ? "true" : "false");
            setChat((prev) => ({...prev, deepThinking: enabled}));
        },
        [setChat]
    );

    const stopGeneration = useCallback(() => {
        const controller = abortRef.current;
        if (!controller) return;
        abortRef.current = null;
        controller.abort();
        setChat((prev) => ({
            ...prev,
            processing: false,
            messages: prev.messages.map((message) =>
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
        }));
    }, [abortRef, setChat]);

    const handleSend = useCallback(
        async (text: string, file?: File) => {
            if (chatRef.current.processing) return;

            const agent = activeAgent;
            const config = AGENTS[agent];
            const {threadId, selectedModel, deepThinking} = chatRef.current;
            if (!threadId) return;

            const trimmedText = text.trim();
            const uploadFile = config.supportsUpload ? file : undefined;
            if (!trimmedText && !uploadFile) return;

            const displayText = trimmedText || config.uploadFallbackText || "上传了一张图片";
            const prompt = trimmedText || config.defaultMessage;

            const controller = new AbortController();
            abortRef.current = controller;
            setChat((prev) => ({...prev, processing: true}));

            try {
                let imageUrl: string | undefined;
                if (uploadFile) {
                    try {
                        imageUrl = await uploadImage(uploadFile, controller.signal);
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

                touchSessionEntry(threadId, prompt);
                addMessage(agent, {role: "user", content: displayText, imageUrl});
                const assistantId = addMessage(agent, assistantPlaceholder(agent)).id;

                await runAgentStream({
                    agent,
                    prompt,
                    imageUrl,
                    threadId,
                    model: selectedModel,
                    enableThinking: deepThinking,
                    signal: controller.signal,
                    handlers: buildStreamHandlers(agent, assistantId, controller),
                });
            } finally {
                if (abortRef.current === controller) {
                    abortRef.current = null;
                    setChat((prev) => ({...prev, processing: false}));
                }
                // 后端在流式请求开始时写入/更新会话摘要，回答结束后按服务端列表校准。
                void refreshSessions();
            }
        },
        [
            activeAgent,
            abortRef,
            addMessage,
            buildStreamHandlers,
            chatRef,
            refreshSessions,
            setChat,
            touchSessionEntry,
        ]
    );

    const handleRegenerate = useCallback(async () => {
        const state = chatRef.current;
        // 只有声明支持重新生成的模式，且末条消息是该模式的助手回答时才可用
        if (state.processing || state.messages.length === 0) return;
        const targetIndex = state.messages.length - 1;
        const target = state.messages[targetIndex];
        const targetAgent = isAgentKey(target.agent) ? target.agent : activeAgent;
        if (target.role !== "assistant" || !AGENTS[targetAgent].supportsRegenerate) return;
        const hasUserQuestion = state.messages
            .slice(0, targetIndex)
            .some((message) => message.role === "user");
        if (!hasUserQuestion) return;

        const {threadId, selectedModel, deepThinking} = state;
        const controller = new AbortController();
        abortRef.current = controller;

        const assistantId = nextMessageId(targetAgent);
        setChat((prev) => {
            const list = prev.messages;
            const index = list.findIndex((message) => message.id === target.id);
            const nextMessages =
                index >= 0
                    ? list.map((message, i) =>
                          i === index
                              ? {
                                    ...assistantPlaceholder(targetAgent),
                                    id: assistantId,
                                    timestamp: Date.now(),
                                }
                              : message
                      )
                    : list;
            return {...prev, messages: nextMessages, processing: true};
        });

        try {
            await runAgentStream({
                agent: targetAgent,
                prompt: "",
                threadId,
                model: selectedModel,
                enableThinking: deepThinking,
                regenerate: true,
                signal: controller.signal,
                handlers: buildStreamHandlers(targetAgent, assistantId, controller),
            });
        } finally {
            if (abortRef.current === controller) {
                abortRef.current = null;
                setChat((prev) => ({...prev, processing: false}));
            }
            void refreshSessions();
        }
    }, [
        activeAgent,
        abortRef,
        buildStreamHandlers,
        chatRef,
        nextMessageId,
        refreshSessions,
        setChat,
    ]);

    return {
        setSelectedModel,
        setDeepThinking,
        handleSend,
        handleRegenerate,
        stopGeneration,
    };
}
