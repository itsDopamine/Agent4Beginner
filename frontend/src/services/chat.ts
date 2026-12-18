/**
 * 对话基础接口：旧版裸文本流、历史读取与清空
 */
import type {
    AgentKey,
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
    thinking?: string;
    steps?: ProcessStep[];
    usage?: ChatHistoryUsage;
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

/**
 * 清空聊天历史
 */
export async function clearChatHistory(threadId: string, agent: AgentKey = "chef"): Promise<void> {
    const response = await fetch(
        `${getAgentBase(agent)}/api/v1/chat/messages?thread_id=${encodeURIComponent(threadId)}`,
        {method: "DELETE"}
    );
    if (!response.ok) {
        throw new Error("清空历史消息失败");
    }
}
