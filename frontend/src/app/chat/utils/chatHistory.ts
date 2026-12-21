/**
 * 后端历史消息 → 前端 Message 模型。
 * 字段归一化复用 utils/normalize，与事件流保持同一套兼容规则。
 */
import {asRecord} from "@/utils/sse";
import type {ChatHistoryMessage} from "@/app/chat/services/chat";
import type {Message, ProcessStep, ThoughtGroup} from "@/types/chat";
import {
    normalizeAgent,
    normalizeSource,
    normalizeStatus,
    normalizeUsage,
} from "@/app/chat/utils/normalize";

interface RawStep {
    id?: unknown;
    name?: unknown;
    query?: unknown;
    args?: unknown;
    batch_id?: unknown;
    note?: unknown;
    result?: unknown;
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
        const args = asRecord(step.args);
        steps.push({
            id,
            name,
            status: normalizeStatus(step.status),
            ...(typeof step.query === "string" && step.query ? {query: step.query} : {}),
            ...(Object.keys(args).length > 0 ? {args} : {}),
            ...(typeof step.batch_id === "string" && step.batch_id
                ? {batchId: step.batch_id}
                : {}),
            ...(typeof step.note === "string" && step.note ? {note: step.note} : {}),
            ...(typeof step.result === "string" && step.result ? {result: step.result} : {}),
            ...(durationMs !== undefined ? {durationMs} : {}),
            ...(typeof step.summary === "string" && step.summary
                ? {summary: step.summary}
                : {}),
            ...(sources && sources.length > 0 ? {sources} : {}),
        });
    }
    return steps.length > 0 ? steps : undefined;
}

/** 思考批次：一段思考连同它触发的工具 id，历史字段为 snake_case。 */
function normalizeThoughtGroups(raw: unknown): ThoughtGroup[] | undefined {
    if (!Array.isArray(raw)) return undefined;
    const groups: ThoughtGroup[] = [];
    for (const item of raw) {
        if (!item || typeof item !== "object") continue;
        const group = item as {id?: unknown; text?: unknown; tool_ids?: unknown};
        if (typeof group.text !== "string" || !group.text.trim()) continue;
        const toolIds = Array.isArray(group.tool_ids)
            ? group.tool_ids.filter((id): id is string => typeof id === "string")
            : [];
        groups.push({
            id: typeof group.id === "string" ? group.id : `tb-${groups.length + 1}`,
            text: group.text,
            toolIds,
        });
    }
    return groups.length > 0 ? groups : undefined;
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
            model: typeof msg.model === "string" && msg.model ? msg.model : undefined,
            thoughtGroups: normalizeThoughtGroups(msg.thought_groups),
            steps: normalizeSteps(msg.steps),
            usage: normalizeUsage(msg.usage),
            agent: normalizeAgent(msg.agent),
        };
    });
}
