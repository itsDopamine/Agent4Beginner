/**
 * 历史会话索引：localStorage 读写、标题与预览生成。
 * 消息正文仍由后端按 thread_id 保存，这里只维护侧栏所需的摘要。
 */
import {AGENTS} from "@/config/agents";
import {readStorage, writeStorage} from "@/utils/storage";
import type {AgentKey, ChatSession, Message} from "@/types/chat";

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

export function titleFromMessages(messages: Message[]): string {
    const firstUser = messages.find((msg) => msg.role === "user" && msg.content.trim());
    return firstUser ? makeSessionTitle(firstUser.content) : "";
}

export function previewFromMessages(messages: Message[]): string {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
        if (messages[i].role === "user" && messages[i].content.trim()) {
            return makeSessionPreview(messages[i].content);
        }
    }
    return "";
}

export function readSessions(agent: AgentKey): ChatSession[] {
    const raw = readStorage(AGENTS[agent].sessionsStorageKey);
    if (!raw) return [];
    try {
        const parsed: unknown = JSON.parse(raw);
        if (!Array.isArray(parsed)) return [];
        const seen = new Set<string>();
        const sessions: ChatSession[] = [];
        for (const item of parsed) {
            if (!item || typeof item !== "object") continue;
            const record = item as Record<string, unknown>;
            const threadId = record.threadId;
            if (typeof threadId !== "string" || !threadId || seen.has(threadId)) continue;
            seen.add(threadId);
            sessions.push({
                threadId,
                title:
                    typeof record.title === "string" && record.title.trim()
                        ? record.title.trim()
                        : AGENTS[agent].newChatLabel,
                preview: typeof record.preview === "string" ? record.preview : "",
                updatedAt:
                    typeof record.updatedAt === "number" && Number.isFinite(record.updatedAt)
                        ? record.updatedAt
                        : Date.now(),
            });
        }
        return sessions;
    } catch (error) {
        console.error(`读取 ${AGENTS[agent].name} 会话列表失败:`, error);
        return [];
    }
}

export function saveSessions(agent: AgentKey, sessions: ChatSession[]): void {
    writeStorage(AGENTS[agent].sessionsStorageKey, JSON.stringify(sessions));
}

/**
 * 首次消息创建会话条目，后续消息刷新预览与时间。
 */
export function touchSession(
    sessions: ChatSession[],
    agent: AgentKey,
    threadId: string,
    text: string,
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
            title: makeSessionTitle(text) || AGENTS[agent].newChatLabel,
            preview: makeSessionPreview(text),
            updatedAt: now,
        },
        ...sessions,
    ];
}

/**
 * 从历史加载后补齐会话摘要（旧版仅保存单个 thread_id 的情况）。
 */
export function mergeHistorySession(
    sessions: ChatSession[],
    agent: AgentKey,
    threadId: string,
    messages: Message[],
    now = Date.now()
): ChatSession[] {
    if (messages.length === 0) return sessions;
    const existing = sessions.find((session) => session.threadId === threadId);
    if (!existing) {
        return [
            {
                threadId,
                title: titleFromMessages(messages) || AGENTS[agent].newChatLabel,
                preview: previewFromMessages(messages),
                updatedAt: now,
            },
            ...sessions,
        ];
    }
    const derivedTitle = titleFromMessages(messages);
    if (existing.title === AGENTS[agent].newChatLabel && derivedTitle) {
        return sessions.map((session) =>
            session.threadId === threadId ? {...session, title: derivedTitle} : session
        );
    }
    return sessions;
}
