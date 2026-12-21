/** 后端 /api/v1/models 返回的可选模型项（与具体模式无关）。 */
export interface ModelOption {
    model: string;
    type: string;
    remaining: number;
    total: number;
    remaining_percent: number | null;
    usage_percent: number | null;
    expires_at: number | null;
}
