/**
 * 后端历史消息 → 前端 Message 模型
 */
import type {ChatHistoryMessage, ChatHistoryUsage} from "@/services/chat";
import type {AgentKey, Message, MessageUsage} from "@/types/chat";

function parseHistoryUsage(raw: ChatHistoryUsage | undefined): MessageUsage | undefined {
    if (!raw) return undefined;
    const tokenCount = (value: unknown) =>
        typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.round(value) : 0;
    const inputTokens = tokenCount(raw.input_tokens);
    const outputTokens = tokenCount(raw.output_tokens);
    const totalTokens = tokenCount(raw.total_tokens) || inputTokens + outputTokens;
    if (inputTokens === 0 && outputTokens === 0 && totalTokens === 0) return undefined;
    return {
        inputTokens,
        outputTokens,
        totalTokens,
        reasoningTokens: tokenCount(raw.reasoning_tokens),
        calls: Math.max(1, tokenCount(raw.calls)),
    };
}

export function historyToMessages(
    agent: AgentKey,
    history: ChatHistoryMessage[]
): Message[] {
    const now = Date.now();
    return history.map((msg, index) => {
        let content = "";
        let imageUrl: string | undefined;
        if (typeof msg.content === "string") {
            content = msg.content;
        } else if (Array.isArray(msg.content)) {
            const parts = msg.content as {type: string; text?: string; url?: string}[];
            for (const part of parts) {
                if (part.type === "text" && part.text) content += part.text;
                else if (part.type === "image" && part.url) imageUrl = part.url;
            }
        }
        return {
            id: `history_${agent}_${index}_${now}`,
            role: msg.role as "user" | "assistant",
            content,
            imageUrl,
            timestamp: now - (history.length - index) * 1000,
            thinking: typeof msg.thinking === "string" ? msg.thinking : undefined,
            steps: Array.isArray(msg.steps) ? msg.steps : undefined,
            usage: parseHistoryUsage(msg.usage),
        };
    });
}
