/**
 * 后端历史消息 → 前端 Message 模型
 */
import type {ChatHistoryMessage, ChatHistoryUsage} from "@/services/chat";
import type {
    AgentKey,
    Message,
    MessageUsage,
    ProcessSource,
    ProcessStep,
    ProcessStepStatus,
} from "@/types/chat";

interface RawSource {
    source?: unknown;
    location?: unknown;
    snippet?: unknown;
    url?: unknown;
    doc_type?: unknown;
    docType?: unknown;
    page?: unknown;
}

interface RawStep {
    id?: unknown;
    name?: unknown;
    query?: unknown;
    status?: unknown;
    duration_ms?: unknown;
    durationMs?: unknown;
    summary?: unknown;
    sources?: unknown;
}

function normalizeAgent(value: unknown): AgentKey | undefined {
    return value === "general" || value === "chef" || value === "genshin"
        ? value
        : undefined;
}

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

function normalizeSource(raw: RawSource): ProcessSource | null {
    if (typeof raw.source !== "string" || !raw.source) return null;
    const docType =
        typeof raw.docType === "string"
            ? raw.docType
            : typeof raw.doc_type === "string"
              ? raw.doc_type
              : undefined;
    const page =
        typeof raw.page === "number" && Number.isFinite(raw.page) && raw.page > 0
            ? Math.round(raw.page)
            : undefined;
    return {
        source: raw.source,
        location: typeof raw.location === "string" ? raw.location : undefined,
        snippet: typeof raw.snippet === "string" ? raw.snippet : undefined,
        url: typeof raw.url === "string" ? raw.url : undefined,
        docType,
        page,
    };
}

function normalizeStatus(value: unknown): ProcessStepStatus {
    return value === "running" || value === "error" || value === "cancelled" ? value : "done";
}

function normalizeSteps(raw: unknown): ProcessStep[] | undefined {
    if (!Array.isArray(raw)) return undefined;
    const steps: ProcessStep[] = [];
    for (const item of raw) {
        if (!item || typeof item !== "object") continue;
        const step = item as RawStep;
        const id = typeof step.id === "string" ? step.id : "";
        const name = typeof step.name === "string" ? step.name : "";
        if (!id && !name) continue;
        const durationMs =
            typeof step.durationMs === "number"
                ? step.durationMs
                : typeof step.duration_ms === "number"
                  ? step.duration_ms
                  : undefined;
        const sources = Array.isArray(step.sources)
            ? step.sources
                  .map((entry) => normalizeSource(entry as RawSource))
                  .filter((source): source is ProcessSource => source !== null)
            : undefined;
        steps.push({
            id,
            name,
            status: normalizeStatus(step.status),
            ...(typeof step.query === "string" && step.query ? {query: step.query} : {}),
            ...(durationMs !== undefined ? {durationMs} : {}),
            ...(typeof step.summary === "string" && step.summary
                ? {summary: step.summary}
                : {}),
            ...(sources && sources.length > 0 ? {sources} : {}),
        });
    }
    return steps.length > 0 ? steps : undefined;
}

export function historyToMessages(history: ChatHistoryMessage[]): Message[] {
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
            id: `history_${index}_${now}`,
            role: msg.role as "user" | "assistant",
            content,
            imageUrl,
            timestamp: msg.timestamp,
            thinking: typeof msg.thinking === "string" ? msg.thinking : undefined,
            steps: normalizeSteps(msg.steps),
            usage: parseHistoryUsage(msg.usage),
            agent: normalizeAgent(msg.agent),
        };
    });
}
