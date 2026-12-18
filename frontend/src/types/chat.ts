/**
 * 聊天相关类型定义
 */

export type MessageRole = "user" | "assistant" | "system";

// 多模态消息内容项
export type MessageContentPart =
    | {type: "text"; text: string}
    | {type: "image"; url: string};

// 单次回答累计 token 用量（同回合多次模型调用已累加）
export interface MessageUsage {
    inputTokens: number;
    outputTokens: number;
    totalTokens: number;
    reasoningTokens: number;
    calls: number;
}

export interface Message {
    id: string;
    role: MessageRole;
    content: string;
    contentParts?: MessageContentPart[];
    imageUrl?: string;
    timestamp: number;
    loading?: boolean;
    streaming?: boolean;
    thinking?: string;
    steps?: ProcessStep[];
    usage?: MessageUsage;
}

export type ProcessStepStatus = "running" | "done" | "error";

export interface ProcessSource {
    source: string;
    location?: string;
}

// Agent 工具调用步骤（对应后端 tool_start / tool_end 事件）
export interface ProcessStep {
    id: string;
    name: string;
    query?: string;
    status: ProcessStepStatus;
    durationMs?: number;
    summary?: string;
    sources?: ProcessSource[];
}

export interface Recipe {
    title: string;
    score?: number;
    reason?: string;
    difficulty?: string;
    url?: string;
    steps?: string[];
    seasonings?: string[];
    cooking_time?: string;
}

// 后端 /api/v1/models 返回的可选模型项
export interface ModelOption {
    model: string;
    type: string;
    remaining: number;
    total: number;
    remaining_percent: number | null;
    usage_percent: number | null;
    expires_at: number | null;
}

// 可切换的两个 Agent
export type AgentKey = "chef" | "genshin";

// 历史会话摘要（按 Agent 分存 localStorage，消息正文由后端 checkpoint 保存）
export interface ChatSession {
    threadId: string;
    title: string;
    preview: string;
    updatedAt: number;
}

// 每个 Agent 的展示文案、接口地址与本地会话键
export interface AgentConfig {
    key: AgentKey;
    name: string;
    eyebrow: string;
    description: string;
    apiBase: string;
    threadStorageKey: string;
    sessionsStorageKey: string;
    themeClass: string;
    emptyIcon: "camera" | "compass";
    emptyNote: string;
    emptyTitle: string;
    emptyCopy: string;
    steps: [string, string, string];
    placeholder: string;
    uploadLabel: string;
    conversationLabel: string;
    newChatLabel: string;
    typingLabel: string;
    defaultMessage: string;
}
