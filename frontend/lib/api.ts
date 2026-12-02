/**
 * API 调用封装
 */
import type {ModelOption} from "@/types/chat";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8001";

const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

/**
 * 上传图片：由后端中转并统一校验体积、类型与频率
 */
export async function uploadImage(file: File): Promise<string> {
    if (file.size > MAX_IMAGE_BYTES) {
        throw new Error("图片不能超过 5MB");
    }

    const response = await fetch(`${API_BASE}/api/v1/images`, {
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
export async function getModels(): Promise<ModelOption[]> {
    const response = await fetch(`${API_BASE}/api/v1/models`);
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
    model?: string
): Promise<void> {
    try {
        const url = new URL(`${API_BASE}/api/v1/chat/stream`);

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
export async function getChatHistory(threadId: string): Promise<{ role: string; content: string }[]> {
    const response = await fetch(`${API_BASE}/api/v1/chat/messages?thread_id=${threadId}`);
    if (!response.ok) {
        throw new Error("获取历史消息失败");
    }
    const data = await response.json();
    return data.messages;
}

/**
 * 清空聊天历史
 */
export async function clearChatHistory(threadId: string): Promise<void> {
    const response = await fetch(`${API_BASE}/api/v1/chat/messages?thread_id=${threadId}`, {
        method: "DELETE",
    });
    if (!response.ok) {
        throw new Error("清空历史消息失败");
    }
}