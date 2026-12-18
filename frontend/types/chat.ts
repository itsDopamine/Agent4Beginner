/**
 * 聊天相关类型定义
 */

export type MessageRole = "user" | "assistant" | "system";

// 多模态消息内容项
export type MessageContentPart =
    | { type: "text"; text: string }
    | { type: "image"; url: string };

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
  contentParts?: MessageContentPart[]; // 多模态内容
  imageUrl?: string; // 兼容旧版
  timestamp: number;
  loading?: boolean;
  streaming?: boolean; // 是否正在流式输出
  thinking?: string; // 模型思考过程（仅返回思考字段的模型有）
  steps?: ProcessStep[]; // Agent 工具调用流程
  usage?: MessageUsage; // 本次回答累计 token 用量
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

// 每个 Agent 的展示文案、接口地址与本地会话键
export interface AgentConfig {
    key: AgentKey;
    name: string;
    eyebrow: string;
    description: string;
    apiBase: string;
    threadStorageKey: string;
    // 主题类名（ genshin 用星海/至冬配色）
    themeClass: string;
    // 空状态
    emptyIcon: "camera" | "compass";
    emptyNote: string;
    emptyTitle: string;
    emptyCopy: string;
    steps: [string, string, string];
    // 输入框与会话区文案
    placeholder: string;
    uploadLabel: string;
    conversationLabel: string;
    newChatLabel: string;
    typingLabel: string;
    defaultMessage: string;
}