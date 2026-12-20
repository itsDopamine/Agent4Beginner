/**
 * 消息结构变换纯函数：不依赖 React，供状态机与 reducer 复用。
 */
import {AGENTS} from "@/config/agents";
import type {ToolEndEvent, ToolStartEvent} from "@/services/events";
import type {AgentKey, Message, ProcessStep} from "@/types/chat";

export function assistantPlaceholder(agent: AgentKey): Omit<Message, "id" | "timestamp"> {
    return {
        role: "assistant",
        content: "",
        streaming: true,
        agent,
        ...(AGENTS[agent].streamKind === "events" ? {thinking: "", steps: []} : {}),
    };
}

export function applyToolStart(message: Message, tool: ToolStartEvent): Message {
    const step: ProcessStep = {
        id: tool.id,
        name: tool.name,
        query: tool.query,
        status: "running",
    };
    return {...message, steps: [...(message.steps ?? []), step]};
}

export function applyToolEnd(message: Message, tool: ToolEndEvent): Message {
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

export function finalizeStreaming(message: Message, error?: Error): Message {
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
