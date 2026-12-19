/**
 * 对话基础接口：会话列表与删除、历史读取、旧版裸文本流
 */
import type {
    AgentKey,
    ChatSession,
    MessageContentPart,
    ProcessStep,
} from "@/types/chat";
import {getAgentBase} from "@/config/agents";

/**
 * 流式聊天（chef 使用的旧版协议：响应体为纯文本分片）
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
                image_url,
                thread_id: threadId,
                ...(model ? {model} : {}),
            }),
            headers: {"Content-Type": "application/json"},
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
            onChunk(decoder.decode(value, {stream: true}));
        }
    } catch (error) {
        onError?.(error as Error);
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
    steps?: ProcessStep[];
    usage?: ChatHistoryUsage;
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
    };
}

/**
 * 获取后端统一维护的历史会话列表（按更新时间倒序）
 */
export async function getChatSessions(agent: AgentKey = "chef"): Promise<ChatSession[]> {
    const response = await fetch(`${getAgentBase(agent)}/api/v1/chat/sessions`);
    if (!response.ok) {
        throw new Error("获取历史会话失败");
    }
    const data = await response.json();
    const records: ChatSessionRecord[] = Array.isArray(data?.sessions) ? data.sessions : [];
    return records.map(toChatSession);
}

/**
 * 删除会话：后端同时清理会话摘要与 checkpoint
 */
export async function deleteChatSession(threadId: string, agent: AgentKey = "chef"): Promise<void> {
    const response = await fetch(
        `${getAgentBase(agent)}/api/v1/chat/sessions/${encodeURIComponent(threadId)}`,
        {method: "DELETE"}
    );
    if (!response.ok) {
        throw new Error("删除会话失败");
    }
}

/**
 * 获取聊天历史
 */
export async function getChatHistory(
    threadId: string,
    agent: AgentKey = "chef"
): Promise<ChatHistoryMessage[]> {
    const response = await fetch(
        `${getAgentBase(agent)}/api/v1/chat/messages?thread_id=${encodeURIComponent(threadId)}`
    );
    if (!response.ok) {
        throw new Error("获取历史消息失败");
    }
    const data = await response.json();
    return data.messages;
}
