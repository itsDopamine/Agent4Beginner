/**
 * 历史会话摘要工具：标题/预览截断与前端乐观更新。
 * 会话列表以后端 /chat/sessions 返回为准，这里不再读写 localStorage。
 */
import type {ChatSession} from "@/types/chat";

const TITLE_MAX_LENGTH = 22;
const PREVIEW_MAX_LENGTH = 42;

export function normalizeText(text: string): string {
    return text.replace(/\s+/g, " ").trim();
}

export function makeSessionTitle(text: string): string {
    const normalized = normalizeText(text);
    if (!normalized) return "";
    return normalized.length > TITLE_MAX_LENGTH
        ? `${normalized.slice(0, TITLE_MAX_LENGTH)}…`
        : normalized;
}

export function makeSessionPreview(text: string): string {
    const normalized = normalizeText(text);
    if (!normalized) return "";
    return normalized.length > PREVIEW_MAX_LENGTH
        ? `${normalized.slice(0, PREVIEW_MAX_LENGTH)}…`
        : normalized;
}

/**
 * 发送消息时先在前端乐观更新会话摘要，回答结束后再用服务端列表校准。
 */
export function touchSession(
    sessions: ChatSession[],
    threadId: string,
    text: string,
    fallbackTitle: string,
    now = Date.now()
): ChatSession[] {
    const existing = sessions.find((session) => session.threadId === threadId);
    if (existing) {
        return sessions.map((session) =>
            session.threadId === threadId
                ? {...session, preview: makeSessionPreview(text), updatedAt: now}
                : session
        );
    }
    return [
        {
            threadId,
            title: makeSessionTitle(text) || fallbackTitle,
            preview: makeSessionPreview(text),
            updatedAt: now,
        },
        ...sessions,
    ];
}
