/** 过程面板相关的纯数据结构：工具调用步骤与思考批次。 */

export type ProcessStepStatus = "running" | "done" | "error" | "cancelled";

/**
 * 一个思考批次：模型一次输出里的 reasoning 是整体思考，连同该次输出触发的一批工具
 * 调用构成一个批次。一段思考只展示一次，通过 toolIds 关联它触发的全部工具步骤。
 */
export interface ThoughtGroup {
    id: string;
    text: string;
    toolIds: string[];
}

export interface ProcessSource {
    source: string;
    location?: string;
    snippet?: string;
    url?: string;
    docType?: string;
    page?: number;
    // 工具分配的全局唯一引用编号，与正文里的 [n] 对应；模型未引用则不展示。
    ref?: number;
}

// Agent 工具调用步骤（对应后端 tool_start / tool_end 事件）
export interface ProcessStep {
    id: string;
    name: string;
    query?: string;
    // agent 轨迹：完整调用参数、模型调用前的说明、工具返回原文，全部保留供展开查看。
    args?: Record<string, unknown>;
    // 该步骤所属的思考批次 id，对应 message.thoughtGroups[].id；思考本身不内嵌到步骤。
    batchId?: string;
    note?: string;
    result?: string;
    status: ProcessStepStatus;
    durationMs?: number;
    summary?: string;
    sources?: ProcessSource[];
    // 工具结果的结构化计数：总量与展示量，供面板提示"展示前 M 条"，避免解析文案
    total?: number;
    shown?: number;
}
