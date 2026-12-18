/**
 * API 调用封装。
 * 所有请求按 agent 解析后端地址：chef -> 8001，genshin -> 8002。
 * chef 走旧版裸文本流；genshin 走 /chat/stream/events 结构化 SSE 事件流。
 */
import type {
    AgentKey,
    MessageContentPart,
    MessageUsage,
    ModelOption,
    ProcessSource,
    ProcessStep,
    ProcessStepStatus,
} from "@/types/chat";
import {getAgentBase} from "@/lib/agents";

const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

/**
 * 上传图片：由后端中转并统一校验体积、类型与频率
 */
export async function uploadImage(file: File, agent: AgentKey = "chef"): Promise<string> {
    if (file.size > MAX_IMAGE_BYTES) {
        throw new Error("图片不能超过 5MB");
    }

    const response = await fetch(`${getAgentBase(agent)}/api/v1/images`, {
        method: "POST",
        body: file,
        headers: {
            "Content-Type": file.type || "application/octet-stream",
        },
    });

    if (!response.ok) {
        const data = await response.json().catch(() => null);
        throw new Error(data?.detail ?? `图片上传失败: ${response.status}`);
    }

    const data = await response.json();
    return data.url;
}

/**
 * 获取可用模型列表
 */
export async function getModels(agent: AgentKey = "chef"): Promise<ModelOption[]> {
    const response = await fetch(`${getAgentBase(agent)}/api/v1/models`);
    if (!response.ok) {
        throw new Error("获取模型列表失败");
    }
    return response.json();
}

/**
 * 流式聊天
 */
export async function streamChat(
    message: string,
    onChunk: (chunk: string) => void,
    image_url?: string,
    onError?: (error: Error) => void,
    onComplete?: () => void,
    threadId?: string,
    model?: string,
    agent: AgentKey = "chef"
): Promise<void> {
    try {
        const url = new URL(
            `${getAgentBase(agent)}/api/v1/chat/stream`,
            typeof window !== "undefined" ? window.location.origin : "http://localhost"
        );

        const response = await fetch(url.toString(), {
            method: "POST",
            body: JSON.stringify({
                message,
                image_url: image_url,
                thread_id: threadId,
                ...(model ? {model} : {}),
            }),
            headers: {
                "Content-Type": "application/json",
            },
        });

        if (!response.ok) {
            throw new Error("请求失败");
        }

        const reader = response.body?.getReader();
        if (!reader) {
            throw new Error("无法读取响应流");
        }

        const decoder = new TextDecoder();

        while (true) {
            const {done, value} = await reader.read();
            if (done) {
                onComplete?.();
                break;
            }

            const chunk = decoder.decode(value, {stream: true});
            onChunk(chunk);
        }
    } catch (error) {
        onError?.(error as Error);
    }
}

/**
 * 结构化事件流解析辅助
 */
export interface ToolStartEvent {
    id: string;
    name: string;
    query: string;
}

export interface ToolEndEvent {
    id: string;
    name: string;
    status: ProcessStepStatus;
    duration_ms: number;
    summary: string;
    sources: ProcessSource[];
}

export interface ChatEventHandlers {
    onThinking?: (delta: string) => void;
    onText?: (delta: string) => void;
    onToolStart?: (tool: ToolStartEvent) => void;
    onToolEnd?: (tool: ToolEndEvent) => void;
    onUsage?: (usage: MessageUsage) => void;
    onDone?: () => void;
    onError?: (error: Error) => void;
}

function asRecord(value: unknown): Record<string, unknown> {
    return value && typeof value === "object" && !Array.isArray(value)
        ? (value as Record<string, unknown>)
        : {};
}

function toTokenCount(value: unknown): number {
    return typeof value === "number" && Number.isFinite(value) && value > 0
        ? Math.round(value)
        : 0;
}

function parseSources(value: unknown): ProcessSource[] {
    if (!Array.isArray(value)) return [];
    const sources: ProcessSource[] = [];
    for (const item of value) {
        const record = asRecord(item);
        if (typeof record.source !== "string" || !record.source) continue;
        sources.push({
            source: record.source,
            location: typeof record.location === "string" ? record.location : undefined,
        });
    }
    return sources;
}

function parseSseFrame(frame: string): { event: string; data: Record<string, unknown> } | null {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of frame.split(/\r?\n/)) {
        if (!line || line.startsWith(":")) continue;
        if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trimStart());
        }
    }
    if (dataLines.length === 0) return null;
    try {
        return {event: eventName, data: asRecord(JSON.parse(dataLines.join("\n")))};
    } catch {
        return null;
    }
}

/**
 * 结构化流式聊天（原神考据助手）：解析 SSE 帧，分发思考、正文与工具过程事件
 */
export async function streamChatEvents(
    message: string,
    handlers: ChatEventHandlers,
    image_url?: string,
    threadId?: string,
    model?: string,
    agent: AgentKey = "genshin"
): Promise<void> {
    let finished = false;

    const dispatch = (frame: string) => {
        const parsed = parseSseFrame(frame);
        if (!parsed) return;
        const {event, data} = parsed;
        if (event === "thinking" && typeof data.delta === "string") {
            handlers.onThinking?.(data.delta);
        } else if (event === "text" && typeof data.delta === "string") {
            handlers.onText?.(data.delta);
        } else if (event === "tool_start") {
            handlers.onToolStart?.({
                id: typeof data.id === "string" ? data.id : "",
                name: typeof data.name === "string" ? data.name : "",
                query: typeof data.query === "string" ? data.query : "",
            });
        } else if (event === "tool_end") {
            handlers.onToolEnd?.({
                id: typeof data.id === "string" ? data.id : "",
                name: typeof data.name === "string" ? data.name : "",
                status: data.status === "error" ? "error" : "done",
                duration_ms: typeof data.duration_ms === "number" ? data.duration_ms : 0,
                summary: typeof data.summary === "string" ? data.summary : "",
                sources: parseSources(data.sources),
            });
        } else if (event === "usage") {
            // 后端 usage 事件为本次回答内多次模型调用的累计值，直接覆盖展示
            const inputTokens = toTokenCount(data.input_tokens);
            const outputTokens = toTokenCount(data.output_tokens);
            const totalTokens = toTokenCount(data.total_tokens) || inputTokens + outputTokens;
            handlers.onUsage?.({
                inputTokens,
                outputTokens,
                totalTokens,
                reasoningTokens: toTokenCount(data.reasoning_tokens),
                calls: Math.max(1, toTokenCount(data.calls)),
            });
        } else if (event === "done") {
            finished = true;
            handlers.onDone?.();
        } else if (event === "error") {
            finished = true;
            const errorMessage =
                typeof data.message === "string" && data.message
                    ? data.message
                    : "考据失败，请稍后再试。";
            handlers.onError?.(new Error(errorMessage));
        }
    };

    try {
        const response = await fetch(`${getAgentBase(agent)}/api/v1/chat/stream/events`, {
            method: "POST",
            body: JSON.stringify({
                message,
                image_url,
                thread_id: threadId,
                ...(model ? {model} : {}),
            }),
            headers: {
                "Content-Type": "application/json",
            },
        });

        if (!response.ok) {
            throw new Error("请求失败");
        }

        const reader = response.body?.getReader();
        if (!reader) {
            throw new Error("无法读取响应流");
        }

        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
            const {done, value} = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, {stream: true});
            const boundary = /\r?\n\r?\n/;
            let match: RegExpExecArray | null;
            while ((match = boundary.exec(buffer)) !== null) {
                const frame = buffer.slice(0, match.index);
                buffer = buffer.slice(match.index + match[0].length);
                dispatch(frame);
            }
        }

        buffer += decoder.decode();
        if (buffer.trim()) {
            for (const frame of buffer.split(/\r?\n\r?\n/)) {
                dispatch(frame);
            }
        }
        if (!finished) {
            handlers.onDone?.();
        }
    } catch (error) {
        handlers.onError?.(error as Error);
    }
}

/**
 * 获取聊天历史
 */
export interface ChatHistoryUsage {
    input_tokens?: number;
    output_tokens?: number;
    total_tokens?: number;
    reasoning_tokens?: number;
    calls?: number;
}

export interface ChatHistoryMessage {
    role: string;
    content: string | MessageContentPart[];
    thinking?: string;
    steps?: ProcessStep[];
    usage?: ChatHistoryUsage;
}

export async function getChatHistory(
    threadId: string,
    agent: AgentKey = "chef"
): Promise<ChatHistoryMessage[]> {
    const response = await fetch(`${getAgentBase(agent)}/api/v1/chat/messages?thread_id=${threadId}`);
    if (!response.ok) {
        throw new Error("获取历史消息失败");
    }
    const data = await response.json();
    return data.messages;
}

/**
 * 清空聊天历史
 */
export async function clearChatHistory(threadId: string, agent: AgentKey = "chef"): Promise<void> {
    const response = await fetch(`${getAgentBase(agent)}/api/v1/chat/messages?thread_id=${threadId}`, {
        method: "DELETE",
    });
    if (!response.ok) {
        throw new Error("清空历史消息失败");
    }
}