/**
 * 对话基础接口：会话列表/重命名/删除、历史读取，以及裸文本流兼容实现。
 * 单应用架构：所有请求走同一后端，agent 作为请求体字段决定模式。
 * 当前所有内置模式均走结构化事件流（services/events.ts）；streamChat 仅为兼容
 * 后端的 text 流协议保留，新增模式默认不需要它。
 */
import type {
    AgentKey,
    ChatRequest,
    ChatSession,
    MessageContentPart,
    ProcessStep,
    ThoughtGroup,
} from "@/types/chat";
import {apiFetch, isAbortError, readStreamChunk, toReadableError} from "@/services/http";

/**
 * 流式聊天（裸文本协议：响应体为纯文本分片，兼容保留，当前内置模式不使用）。
 */
export async function streamChat(
    message: string,
    onChunk: (chunk: string) => void,
    image_url: string | undefined,
    onError: ((error: Error) => void) | undefined,
    onComplete: (() => void) | undefined,
    threadId: string,
    model: string,
    agent: AgentKey,
    signal?: AbortSignal
): Promise<void> {
    try {
        const body: ChatRequest = {
            message,
            agent,
            image_url,
            thread_id: threadId,
            ...(model ? {model} : {}),
        };

        const response = await apiFetch("/api/v1/chat/stream", {
            method: "POST",
            body: JSON.stringify(body),
            signal,
        });

        const reader = response.body?.getReader();
        if (!reader) {
            throw new Error("无法读取响应流");
        }

        const decoder = new TextDecoder();
        while (true) {
            const {done, value} = await readStreamChunk(reader, signal);
            if (done) {
                onComplete?.();
                break;
            }
            if (value) {
                onChunk(decoder.decode(value, {stream: true}));
            }
        }
    } catch (error) {
        // 用户主动停止不回调错误；网络异常/空闲超时仍交给错误路径
        if (signal?.aborted || isAbortError(error)) return;
        onError?.(toReadableError(error));
    }
}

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
    timestamp: number;
    thinking?: string;
    model?: string;
    thought_groups?: ThoughtGroup[];
    steps?: ProcessStep[];
    usage?: ChatHistoryUsage;
    agent?: string;
}

interface ChatSessionRecord {
    thread_id: string;
    title: string;
    preview: string;
    created_at: number;
    updated_at: number;
}

function toChatSession(record: ChatSessionRecord): ChatSession {
    return {
        threadId: record.thread_id,
        title: record.title,
        preview: record.preview,
        updatedAt: record.updated_at,
        createdAt: record.created_at,
    };
}

/**
 * 获取后端统一维护的历史会话列表（按更新时间倒序，全局单 thread 空间）
 * query 非空时走后端搜索：匹配标题、预览与消息正文
 */
export async function getChatSessions(query = ""): Promise<ChatSession[]> {
    const keyword = query.trim();
    const path = keyword
        ? `/api/v1/chat/sessions?q=${encodeURIComponent(keyword)}`
        : "/api/v1/chat/sessions";
    const response = await apiFetch(path);
    const data = await response.json();
    const records: ChatSessionRecord[] = Array.isArray(data?.sessions) ? data.sessions : [];
    return records.map(toChatSession);
}

/**
 * 重命名会话：后端校验 1~60 字并返回更新后的会话摘要
 */
export async function renameChatSession(
    threadId: string,
    title: string
): Promise<ChatSession> {
    const response = await apiFetch(
        `/api/v1/chat/sessions/${encodeURIComponent(threadId)}`,
        {
            method: "PATCH",
            body: JSON.stringify({title}),
        }
    );
    const data = await response.json();
    const record = data?.session as ChatSessionRecord | undefined;
    if (!record) {
        throw new Error("重命名会话失败");
    }
    return toChatSession(record);
}

/**
 * 删除会话：后端同时清理会话摘要与 checkpoint
 */
export async function deleteChatSession(threadId: string): Promise<void> {
    await apiFetch(`/api/v1/chat/sessions/${encodeURIComponent(threadId)}`, {
        method: "DELETE",
    });
}

/**
 * 获取聊天历史
 */
export async function getChatHistory(threadId: string): Promise<ChatHistoryMessage[]> {
    const response = await apiFetch(
        `/api/v1/chat/messages?thread_id=${encodeURIComponent(threadId)}`
    );
    const data = await response.json();
    return Array.isArray(data?.messages) ? data.messages : [];
}
