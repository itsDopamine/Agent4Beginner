/** 结构化菜谱结果（通用数据展示结构）。 */
export interface Recipe {
    title: string;
    score?: number;
    reason?: string;
    difficulty?: string;
    url?: string;
    steps?: string[];
    seasonings?: string[];
    cooking_time?: string;
}
