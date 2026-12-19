/**
 * 模型列表与额度
 */
import type {AgentKey, ModelOption} from "@/types/chat";
import {getAgentBase} from "@/config/agents";

export async function getModels(agent: AgentKey = "chef"): Promise<ModelOption[]> {
    const response = await fetch(`${getAgentBase(agent)}/api/v1/models`);
    if (!response.ok) {
        throw new Error("获取模型列表失败");
    }
    return response.json();
}
