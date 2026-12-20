/**
 * 聊天相关类型定义
 */

export type MessageRole = "user" | "assistant" | "system";

// 模式 key：与后端 modes/registry.py 保持一致。单 thread 内可切换，消息带 agent 标签。
export type AgentKey = "general" | "chef" | "genshin";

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
    stopped?: boolean;
    thinking?: string;
    steps?: ProcessStep[];
    usage?: MessageUsage;
    // 该消息所属模式（后端按 agent 标签存储）；用于在同一会话里区分不同模式的回答
    agent?: AgentKey;
}

export type ProcessStepStatus = "running" | "done" | "error" | "cancelled";

export interface ProcessSource {
    source: string;
    location?: string;
    snippet?: string;
    url?: string;
    docType?: string;
    page?: number;
    // 工具分配的全局唯一引用编号，与正文里的 [n] 对应；模型未引用则不展示。
    ref?: number;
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
    // 工具结果的结构化计数：总量与展示量，供面板提示"展示前 M 条"，避免解析文案
    total?: number;
    shown?: number;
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

// 历史会话摘要（由后端 /chat/sessions 统一返回，本地只记录当前选中的 thread_id）
export interface ChatSession {
    threadId: string;
    title: string;
    preview: string;
    updatedAt: number;
    createdAt?: number;
}

// 对话请求参数（文本流与事件流共用；agent 决定后端使用哪个模式）
export interface ChatRequest {
    message: string;
    thread_id: string;
    agent: AgentKey;
    model?: string;
    image_url?: string;
    regenerate?: boolean;
    // 深度思考开关：不传则沿用模型默认，true/false 显式开/关
    enable_thinking?: boolean;
}

// 每个模式的展示文案与图标。所有模式共用一个后端与一个 thread_id。
// 凡涉及模式专属文案（标题、横幅、占位、图片替代文本）都在此声明，
// 通用组件只读取配置，不得写死任何模式名。
export interface AgentConfig {
    key: AgentKey;
    name: string;
    shortName: string;
    eyebrow: string;
    description: string;
    // 图标名，供输入区模式选择器与消息角标使用
    icon: "sparkles" | "chef-hat" | "compass";
    // 流式协议与能力开关：与后端 modes/registry.py 的 stream_kind 对齐
    streamKind: "text" | "events";
    supportsUpload: boolean;
    supportsRegenerate: boolean;
    emptyIcon: "camera" | "compass" | "sparkles";
    emptyNote: string;
    emptyTitle: string;
    emptyCopy: string;
    steps: [string, string, string];
    placeholder: string;
    uploadLabel?: string;
    conversationLabel: string;
    newChatLabel: string;
    typingLabel: string;
    // 过程面板标题（模式声明，通用组件按状态取用）
    processTitle: string;
    processRunningTitle: string;
    // 工作区顶部状态横幅（可选）：模式专属提示，由布局通用渲染
    notice?: {prefix: string; highlight: string; suffix: string};
    // 图片替代文本与"仅上传图片"时的用户消息占位文案（可选）
    imageAlt?: string;
    uploadFallbackText?: string;
    defaultMessage: string;
}
