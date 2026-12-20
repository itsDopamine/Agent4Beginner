/**
 * 结构化事件流（所有模式统一）：解析 SSE 帧，分发思考、正文、工具过程与 token 用量。
 */
import type {
    AgentKey,
    ChatRequest,
    MessageUsage,
    ProcessSource,
    ProcessStepStatus,
} from "@/types/chat";
import {DEFAULT_AGENT} from "@/config/agents";
import {
    normalizeUsage,
    parseSources,
    toTokenCount,
} from "@/utils/normalize";
import {apiFetch, isAbortError, readStreamChunk, toReadableError} from "@/services/http";
import {parseSseFrame} from "@/services/sse";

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
    // 后端返回的结构化计数：总量与展示量；面板据此提示，不再解析文案
    total?: number;
    shown?: number;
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

export interface StreamChatEventsOptions {
    threadId: string;
    model?: string;
    agent?: AgentKey;
    imageUrl?: string;
    enableThinking?: boolean;
    regenerate?: boolean;
    signal?: AbortSignal;
}

function dispatchEvent(
    event: string,
    data: Record<string, unknown>,
    handlers: ChatEventHandlers
): boolean {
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
            total: toTokenCount(data.total) || undefined,
            shown: toTokenCount(data.shown) || undefined,
        });
    } else if (event === "usage") {
        // 后端 usage 为本次回答内多次模型调用的累计值，直接覆盖展示
        const usage = normalizeUsage(data);
        if (usage) handlers.onUsage?.(usage);
    } else if (event === "done") {
        handlers.onDone?.();
        return true;
    } else if (event === "error") {
        const message =
            typeof data.message === "string" && data.message
                ? data.message
                : "回答失败，请稍后再试。";
        handlers.onError?.(new Error(message));
        return true;
    }
    return false;
}

export async function streamChatEvents(
    message: string,
    handlers: ChatEventHandlers,
    options: StreamChatEventsOptions
): Promise<void> {
    const {
        threadId, model, agent = DEFAULT_AGENT, imageUrl, enableThinking, regenerate = false, signal,
    } = options;
    let finished = false;

    const handleFrame = (frame: string) => {
        const parsed = parseSseFrame(frame);
        if (!parsed) return;
        if (dispatchEvent(parsed.event, parsed.data, handlers)) {
            finished = true;
        }
    };

    try {
        // 所有模式统一走事件流；图片模式带 image_url，深度思考开关逐请求传递，
        // 重新生成时 message 传空串
        const body: ChatRequest = {
            message: regenerate ? "" : message,
            agent,
            thread_id: threadId,
            ...(imageUrl ? {image_url: imageUrl} : {}),
            ...(model ? {model} : {}),
            ...(enableThinking !== undefined ? {enable_thinking: enableThinking} : {}),
            ...(regenerate ? {regenerate: true} : {}),
        };

        const response = await apiFetch("/api/v1/chat/stream/events", {
            method: "POST",
            body: JSON.stringify(body),
            signal,
        });

        const reader = response.body?.getReader();
        if (!reader) {
            throw new Error("无法读取响应流");
        }

        const decoder = new TextDecoder();
        let buffer = "";
        const boundary = /\r?\n\r?\n/;

        while (true) {
            const {done, value} = await readStreamChunk(reader, signal);
            if (done) break;
            if (!value) continue;
            buffer += decoder.decode(value, {stream: true});
            let match: RegExpExecArray | null;
            while ((match = boundary.exec(buffer)) !== null) {
                const frame = buffer.slice(0, match.index);
                buffer = buffer.slice(match.index + match[0].length);
                handleFrame(frame);
            }
        }

        buffer += decoder.decode();
        if (buffer.trim()) {
            for (const frame of buffer.split(/\r?\n\r?\n/)) {
                handleFrame(frame);
            }
        }
        if (!finished) {
            handlers.onDone?.();
        }
    } catch (error) {
        // 用户主动停止不回调错误；网络异常/空闲超时仍交给错误路径
        if (signal?.aborted || isAbortError(error)) return;
        handlers.onError?.(toReadableError(error));
    }
}
