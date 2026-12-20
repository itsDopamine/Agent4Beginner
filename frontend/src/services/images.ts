/**
 * 图片上传：仅私厨使用，后端中转 OSS，并统一校验体积、类型与频率
 */
import type {AgentKey} from "@/types/chat";
import {apiFetch} from "@/services/http";

const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

export async function uploadImage(
    file: File,
    agent: AgentKey = "chef",
    signal?: AbortSignal
): Promise<string> {
    if (file.size > MAX_IMAGE_BYTES) {
        throw new Error("图片不能超过 5MB");
    }

    const response = await apiFetch(agent, "/api/v1/images", {
        method: "POST",
        body: file,
        headers: {"Content-Type": file.type || "application/octet-stream"},
        signal,
    });

    const data = await response.json();
    return data.url;
}
