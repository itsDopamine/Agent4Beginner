/**
 * 后端数据 → 前端模型的归一化纯函数（单一事实源）。
 *
 * 事件流（services/events.ts）与历史消息（utils/chat-history.ts）都收到同形状
 * 的后端字段（snake_case / doc_type / duration_ms 等），统一在这里做兼容映射，
 * 避免两处逐字维护、日后改一处漏一处。
 */
import {isAgentKey} from "@/config/agents";
import {asRecord} from "@/services/sse";
import type {
    AgentKey,
    MessageUsage,
    ProcessSource,
    ProcessStepStatus,
} from "@/types/chat";

export function toTokenCount(value: unknown): number {
    return typeof value === "number" && Number.isFinite(value) && value > 0
        ? Math.round(value)
        : 0;
}

export function normalizeAgent(value: unknown): AgentKey | undefined {
    return isAgentKey(value) ? value : undefined;
}

export function normalizeStatus(value: unknown): ProcessStepStatus {
    return value === "running" || value === "error" || value === "cancelled"
        ? value
        : "done";
}

function pickString(record: Record<string, unknown>, ...keys: string[]): string | undefined {
    for (const key of keys) {
        const value = record[key];
        if (typeof value === "string" && value) return value;
    }
    return undefined;
}

function pickPositiveInt(record: Record<string, unknown>, ...keys: string[]): number | undefined {
    for (const key of keys) {
        const value = record[key];
        if (typeof value === "number" && Number.isFinite(value) && value > 0) {
            return Math.round(value);
        }
    }
    return undefined;
}

/** 来源字段：同时兼容 doc_type/docType，容忍缺字段的脏数据。 */
export function normalizeSource(value: unknown): ProcessSource | null {
    const record = asRecord(value);
    const source = pickString(record, "source");
    if (!source) return null;
    const docType = pickString(record, "doc_type", "docType");
    const page = pickPositiveInt(record, "page");
    const ref = pickPositiveInt(record, "ref");
    return {
        source,
        location: pickString(record, "location"),
        snippet: pickString(record, "snippet"),
        url: pickString(record, "url"),
        ...(docType ? {docType} : {}),
        ...(page !== undefined ? {page} : {}),
        ...(ref !== undefined ? {ref} : {}),
    };
}

export function parseSources(value: unknown): ProcessSource[] {
    if (!Array.isArray(value)) return [];
    const sources: ProcessSource[] = [];
    for (const item of value) {
        const source = normalizeSource(item);
        if (source) sources.push(source);
    }
    return sources;
}

/** token 用量：后端为 snake_case 累计值，空值返回 undefined（不展示）。 */
export function normalizeUsage(value: unknown): MessageUsage | undefined {
    const record = asRecord(value);
    const inputTokens = toTokenCount(record.input_tokens);
    const outputTokens = toTokenCount(record.output_tokens);
    const totalTokens = toTokenCount(record.total_tokens) || inputTokens + outputTokens;
    if (inputTokens === 0 && outputTokens === 0 && totalTokens === 0) return undefined;
    return {
        inputTokens,
        outputTokens,
        totalTokens,
        reasoningTokens: toTokenCount(record.reasoning_tokens),
        calls: Math.max(1, toTokenCount(record.calls)),
    };
}
