/**
 * Agent 流式回答适配：根据 Agent 选择旧版文本流或结构化事件流。
 */
import {streamChat} from "@/services/chat";
import {streamChatEvents} from "@/services/events";
import type {ToolEndEvent, ToolStartEvent} from "@/services/events";
import type {AgentKey, MessageUsage} from "@/types/chat";

export interface AgentStreamHandlers {
    onText: (delta: string) => void;
    onThinking: (delta: string) => void;
    onUsage: (usage: MessageUsage) => void;
    onToolStart: (tool: ToolStartEvent) => void;
    onToolEnd: (tool: ToolEndEvent) => void;
    onFinish: (error?: Error) => void;
}

export interface RunAgentStreamParams {
    agent: AgentKey;
    prompt: string;
    imageUrl?: string;
    threadId: string;
    model: string;
    regenerate?: boolean;
    signal?: AbortSignal;
    handlers: AgentStreamHandlers;
}

export async function runAgentStream({
    agent,
    prompt,
    imageUrl,
    threadId,
    model,
    regenerate = false,
    signal,
    handlers,
}: RunAgentStreamParams): Promise<void> {
    if (agent === "genshin") {
        await streamChatEvents(
            prompt,
            {
                onThinking: handlers.onThinking,
                onText: handlers.onText,
                onUsage: handlers.onUsage,
                onToolStart: handlers.onToolStart,
                onToolEnd: handlers.onToolEnd,
                onDone: () => handlers.onFinish(),
                onError: (error) => handlers.onFinish(error),
            },
            {threadId, model, agent, regenerate, signal}
        );
        return;
    }

    await streamChat(
        prompt,
        handlers.onText,
        imageUrl,
        (error) => handlers.onFinish(error),
        () => handlers.onFinish(),
        threadId,
        model,
        agent,
        signal
    );
}
