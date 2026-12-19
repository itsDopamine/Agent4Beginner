/**
 * 统一请求层：拼接 Agent 后端地址、携带登录/游客身份 Cookie、解析错误文案，
 * 并封装流式读取的空闲超时与主动中止区分。
 */
import {AGENT_ORDER, getAgentBase} from "@/config/agents";
import type {AgentKey} from "@/types/chat";

export const NETWORK_ERROR_MESSAGE = "网络连接失败，请确认后端服务已启动后重试。";
export const TIMEOUT_ERROR_MESSAGE = "响应超时，请稍后重试。";
export const STREAM_IDLE_TIMEOUT_MS = 60_000;

export class ApiError extends Error {
    status?: number;

    constructor(message: string, status?: number) {
        super(message);
        this.name = "ApiError";
        this.status = status;
    }
}

// 用户主动停止生成时抛出，不当作错误处理
export class RequestAbortedError extends Error {
    constructor(message = "请求已停止") {
        super(message);
        this.name = "AbortError";
    }
}

export function isAbortError(error: unknown): boolean {
    if (error instanceof RequestAbortedError) return true;
    return error instanceof Error && error.name === "AbortError";
}

async function readErrorDetail(response: Response): Promise<string> {
    try {
        const text = await response.text();
        if (!text) return "";
        let data: unknown;
        try {
            data = JSON.parse(text);
        } catch {
            return text.trim().slice(0, 200);
        }
        const record =
            data && typeof data === "object" ? (data as Record<string, unknown>) : {};
        if (typeof record.detail === "string" && record.detail.trim()) {
            return record.detail.trim();
        }
        if (Array.isArray(record.detail)) {
            const parts = record.detail
                .map((item) => {
                    if (typeof item === "string") return item;
                    if (item && typeof item === "object" && "msg" in item) {
                        const msg = (item as {msg?: unknown}).msg;
                        return typeof msg === "string" ? msg : "";
                    }
                    return "";
                })
                .filter(Boolean);
            if (parts.length > 0) return parts.join("；");
        }
        if (typeof record.message === "string" && record.message.trim()) {
            return record.message.trim();
        }
    } catch {
        // 响应体读取失败时由调用方兜底
    }
    return "";
}

export async function apiFetch(
    agent: AgentKey,
    path: string,
    init: RequestInit = {}
): Promise<Response> {
    const headers = new Headers(init.headers);
    if (typeof init.body === "string" && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
    }

    let response: Response;
    try {
        response = await fetch(`${getAgentBase(agent)}${path}`, {
            ...init,
            headers,
            credentials: init.credentials ?? "include",
        });
    } catch (error) {
        if (init.signal?.aborted) {
            throw new RequestAbortedError();
        }
        if (error instanceof Error && error.name === "TimeoutError") {
            throw new ApiError(TIMEOUT_ERROR_MESSAGE);
        }
        if (isAbortError(error)) {
            throw new RequestAbortedError();
        }
        throw new ApiError(NETWORK_ERROR_MESSAGE);
    }

    if (!response.ok) {
        const detail = await readErrorDetail(response);
        throw new ApiError(detail || `请求失败（HTTP ${response.status}）`, response.status);
    }
    return response;
}

/**
 * 账号/身份类公共接口：按 8001、8002 顺序尝试，只有网络失败或超时才回退下一个服务；
 * 业务错误（4xx/5xx）和主动中止原样抛出。
 */
export async function apiFetchAnyAgent(
    path: string,
    init: RequestInit = {}
): Promise<Response> {
    let lastError: unknown = null;
    for (const agent of AGENT_ORDER) {
        try {
            return await apiFetch(agent, path, init);
        } catch (error) {
            if (error instanceof RequestAbortedError || isAbortError(error)) throw error;
            if (error instanceof ApiError && error.status !== undefined) throw error;
            lastError = error;
        }
    }
    throw lastError instanceof Error ? lastError : new ApiError(NETWORK_ERROR_MESSAGE);
}

export function toReadableError(error: unknown, fallback = NETWORK_ERROR_MESSAGE): Error {
    if (error instanceof ApiError || error instanceof RequestAbortedError) return error;
    if (isAbortError(error)) return new RequestAbortedError();
    if (error instanceof Error) {
        if (error.name === "TypeError") return new ApiError(NETWORK_ERROR_MESSAGE);
        return error;
    }
    return new ApiError(fallback);
}

/**
 * 读取流式响应的下一块数据：空闲超过 idleTimeoutMs 判定超时；外部 signal 中止判定为用户停止。
 */
export function readStreamChunk(
    reader: ReadableStreamDefaultReader<Uint8Array>,
    signal?: AbortSignal,
    idleTimeoutMs = STREAM_IDLE_TIMEOUT_MS
): Promise<ReadableStreamReadResult<Uint8Array>> {
    return new Promise((resolve, reject) => {
        let settled = false;
        let timer: ReturnType<typeof setTimeout> | null = null;

        const settle = (action: () => void) => {
            if (settled) return;
            settled = true;
            if (timer) clearTimeout(timer);
            signal?.removeEventListener("abort", handleAbort);
            action();
        };

        const handleAbort = () => {
            void reader.cancel().catch(() => undefined);
            settle(() => reject(new RequestAbortedError()));
        };

        if (signal?.aborted) {
            handleAbort();
            return;
        }

        timer = setTimeout(() => {
            void reader.cancel().catch(() => undefined);
            settle(() => reject(new ApiError(TIMEOUT_ERROR_MESSAGE)));
        }, idleTimeoutMs);

        signal?.addEventListener("abort", handleAbort, {once: true});

        reader.read().then(
            (result) => settle(() => resolve(result)),
            (error) => {
                if (signal?.aborted) {
                    settle(() => reject(new RequestAbortedError()));
                } else {
                    settle(() =>
                        reject(error instanceof Error ? error : new Error(String(error)))
                    );
                }
            }
        );
    });
}
