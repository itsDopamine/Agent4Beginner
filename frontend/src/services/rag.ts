/**
 * 知识库维护请求层：状态、更新与连接重载。
 * 后端默认关闭维护接口，前端入口由 NEXT_PUBLIC_RAG_ONLINE_UPDATE 控制。
 */
import {apiFetch} from "@/services/http";

export interface RagSourceStatus {
    source: string;
    kind?: string;
    doc_type?: string;
    chunks: number;
    sha256?: string;
    indexed: boolean;
}

export interface RagStatus {
    rag_id?: string;
    collection: string;
    configured_collection?: string;
    active_collection?: string;
    schema_version: number;
    embedding_model: string;
    hybrid_enabled: boolean;
    sparse_enabled?: boolean;
    rerank_enabled: boolean;
    rerank_model?: string;
    exists: boolean;
    count: number;
    sources: RagSourceStatus[];
    cache?: Record<string, unknown>;
    online_update_enabled?: boolean;
    error?: string;
}

export interface RagUpdatePayload {
    mode: "incremental" | "full";
    dry_run?: boolean;
    force?: boolean;
    only_ids?: string[];
    collection?: string;
}

export interface RagUpdateResult {
    rag_id?: string;
    mode: string;
    total: number;
    added: number;
    updated: number;
    unchanged: number;
    removed: number;
    chunks: number;
    written: number;
    deleted: number;
    failures: string[];
    notes?: string[];
    dry_run: boolean;
    collection: string;
}

async function readJson<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await apiFetch(path, init);
    return (await response.json()) as T;
}

function ragPath(ragId: string, action: string): string {
    return `/api/v1/rag/${encodeURIComponent(ragId)}/${action}`;
}

export function getRagStatus(ragId = "genshin"): Promise<RagStatus> {
    return readJson<RagStatus>(ragPath(ragId, "status"));
}

export function updateRag(
    payload: RagUpdatePayload,
    ragId = "genshin",
): Promise<RagUpdateResult> {
    return readJson<RagUpdateResult>(ragPath(ragId, "update"), {
        method: "POST",
        body: JSON.stringify(payload),
    });
}

export function reloadRag(ragId = "genshin"): Promise<RagStatus> {
    return readJson<RagStatus>(ragPath(ragId, "reload"), {method: "POST"});
}
