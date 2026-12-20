/**
 * 后端历史消息 → 前端 Message 模型。
 * 字段归一化复用 utils/normalize，与事件流保持同一套兼容规则。
 */
import type {ChatHistoryMessage} from "@/services/chat";
import type {Message, ProcessStep} from "@/types/chat";
import {
    normalizeAgent,
    normalizeSource,
    normalizeStatus,
    normalizeUsage,
} from "@/utils/normalize";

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
                  .map((entry) => normalizeSource(entry))
                  .filter((source): source is NonNullable<typeof source> => source !== null)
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
            usage: normalizeUsage(msg.usage),
            agent: normalizeAgent(msg.agent),
        };
    });
}
