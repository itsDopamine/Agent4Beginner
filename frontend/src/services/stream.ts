/**
 * Agent 流式回答适配：根据模式配置选择结构化事件流或旧版文本流。
 */
import {AGENTS} from "@/config/agents";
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
    enableThinking?: boolean;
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
    enableThinking,
    regenerate = false,
    signal,
    handlers,
}: RunAgentStreamParams): Promise<void> {
    if (AGENTS[agent].streamKind === "events") {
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
            {threadId, model, agent, imageUrl, enableThinking, regenerate, signal}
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
