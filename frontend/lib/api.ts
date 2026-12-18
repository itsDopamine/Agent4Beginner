/**
 * API 调用封装。
 * 所有请求按 agent 解析后端地址：chef -> 8001，genshin -> 8002。
 * 流式协议保持裸文本分片拼接，不解析 data: 帧。
 */
import type {AgentKey, ModelOption} from "@/types/chat";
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
 * 获取聊天历史
 */
export async function getChatHistory(
    threadId: string,
    agent: AgentKey = "chef"
): Promise<{ role: string; content: string }[]> {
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