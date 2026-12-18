/**
 * Agent 配置 registry：厨师与原神世界观两个独立服务。
 *
 * - chef（AI 私人厨师）：默认 http://localhost:8001，沿用 NEXT_PUBLIC_API_BASE。
 * - genshin（原神世界观考据助手）：默认 http://localhost:8002，走 NEXT_PUBLIC_GENSHIN_API_BASE。
 * 同源部署（FastAPI 托管 frontend/out）时环境变量可留空，请求走相对路径。
 */
import type {AgentConfig, AgentKey} from "@/types/chat";

function resolveBase(envValue: string | undefined, fallback: string): string {
    // 显式空串表示同源部署，走相对路径；未设置则用默认端口。
    if (envValue !== undefined) return envValue.replace(/\/$/, "");
    return fallback;
}

const CHEF_BASE = resolveBase(process.env.NEXT_PUBLIC_API_BASE, "http://localhost:8001");
const GENSHIN_BASE = resolveBase(process.env.NEXT_PUBLIC_GENSHIN_API_BASE, "http://localhost:8002");

export const AGENTS: Record<AgentKey, AgentConfig> = {
    chef: {
        key: "chef",
        name: "AI 私人厨师",
        eyebrow: "Kitchen Note",
        description: "上传食材，给你一份今晚就能开做的家常菜谱",
        apiBase: CHEF_BASE,
        threadStorageKey: "chef_thread_id",
        sessionsStorageKey: "chef_sessions_v1",
        themeClass: "theme-chef",
        emptyIcon: "camera",
        emptyNote: "食材照片",
        emptyTitle: "今晚吃什么",
        emptyCopy: "上传食材照片，或直接说说你有什么，我来帮你决定今晚的菜。",
        steps: ["拍照或说出食材", "告诉我口味偏好", "拿到可执行的菜谱"],
        placeholder: "说说食材，或拍照…",
        uploadLabel: "上传食材图片",
        conversationLabel: "这一餐",
        newChatLabel: "新的一餐",
        typingLabel: "正在翻菜谱…",
        defaultMessage: "这是我冰箱里的食物，帮我看看能做什么佳肴？",
    },
    genshin: {
        key: "genshin",
        name: "提瓦特考据助手",
        eyebrow: "Snezhnaya Archive",
        description: "基于至冬史料与原神设定集，回答你的提瓦特考据问题",
        apiBase: GENSHIN_BASE,
        threadStorageKey: "genshin_thread_id",
        sessionsStorageKey: "genshin_sessions_v1",
        themeClass: "theme-genshin",
        emptyIcon: "compass",
        emptyNote: "提瓦特见闻",
        emptyTitle: "向群玉阁提问",
        emptyCopy: "问一个关于提瓦特历史、人物或剧情的问题，我会优先依据本地资料库作答并标注来源。",
        steps: ["提出考据问题", "检索至冬史料与设定集", "给出带来源的回答"],
        placeholder: "问问提瓦特的历史、人物或剧情…",
        uploadLabel: "上传参考资料图片",
        conversationLabel: "这段考据",
        newChatLabel: "新的问题",
        typingLabel: "正在翻阅史料…",
        defaultMessage: "根据资料库，至冬愚人众的女皇是谁？",
    },
};

export const AGENT_ORDER: AgentKey[] = ["chef", "genshin"];

export function getAgentBase(key: AgentKey): string {
    return AGENTS[key].apiBase;
}
