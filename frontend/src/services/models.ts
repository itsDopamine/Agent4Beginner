/**
 * 模型列表与额度：挂载/展开菜单走后端 TTL 缓存，手动刷新带 refresh=1 强制更新。
 * 模型列表是全局接口，与具体模式无关。
 */
import type {ModelOption} from "@/types/chat";
import {apiFetch} from "@/services/http";

export async function getModels(refresh = false): Promise<ModelOption[]> {
    const response = await apiFetch(`/api/v1/models${refresh ? "?refresh=1" : ""}`);
    return response.json();
}
