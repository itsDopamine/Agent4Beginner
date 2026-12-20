/**
 * Agent 模式配置 registry：单应用、单后端、单 thread_id，三种模式共用一个工作区。
 *
 * - 所有模式请求同一个后端（默认 http://<当前页面主机>:8001，同源部署走相对路径）。
 * - 默认 general（通用助手）；用户可在输入框的模式选择器里手动切到 chef / genshin。
 * - 新增模式只需在后端 modes/registry.py 注册、这里加一项、types/chat.ts 的 AgentKey 加字面量。
 * - 所有模式专属文案集中在此；通用组件通过 config 读取，禁止在组件里写死模式名。
 */
import type {AgentConfig, AgentKey} from "@/types/chat";

function defaultBase(): string {
    const host =
        typeof window !== "undefined" && window.location.hostname
            ? window.location.hostname
            : "localhost";
    return `http://${host}:8001`;
}

function resolveBase(envValue: string | undefined): string {
    // 显式空串表示同源部署，走相对路径；未设置则按当前页面主机名 + 8001 拼接。
    if (envValue !== undefined) return envValue.replace(/\/$/, "");
    return defaultBase();
}

// 单应用只有一个后端地址；保留 NEXT_PUBLIC_API_BASE 兼容旧部署。
export const API_BASE = resolveBase(process.env.NEXT_PUBLIC_API_BASE);

export const AGENTS: Record<AgentKey, AgentConfig> = {
    general: {
        key: "general",
        name: "通用助手",
        shortName: "通用",
        eyebrow: "General Assistant",
        description: "日常问答、写作与思路整理",
        icon: "sparkles",
        streamKind: "events",
        supportsUpload: false,
        supportsRegenerate: false,
        emptyIcon: "sparkles",
        emptyNote: "随手记",
        emptyTitle: "今天聊点什么",
        emptyCopy: "问一个日常问题，或让我帮你写点东西。需要专业模式时，从输入框左下角切换。",
        steps: ["写下你的问题", "直接开始对话", "继续追问或切换模式"],
        placeholder: "问点什么，或让我帮你写点东西…",
        conversationLabel: "这段对话",
        newChatLabel: "新的对话",
        typingLabel: "正在思考…",
        processTitle: "执行过程",
        processRunningTitle: "正在执行…",
        defaultMessage: "你好，简单介绍一下你自己？",
    },
    chef: {
        key: "chef",
        name: "AI 私人厨师",
        shortName: "私厨",
        eyebrow: "Kitchen Note",
        description: "上传食材，给你一份今晚就能开做的家常菜谱",
        icon: "chef-hat",
        streamKind: "events",
        supportsUpload: true,
        supportsRegenerate: false,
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
        processTitle: "处理过程",
        processRunningTitle: "正在处理…",
        imageAlt: "食材照片",
        uploadFallbackText: "上传了一张食材图片",
        defaultMessage: "这是我冰箱里的食物，帮我看看能做什么佳肴？",
    },
    genshin: {
        key: "genshin",
        name: "提瓦特考据助手",
        shortName: "提瓦特",
        eyebrow: "Snezhnaya Archive",
        description: "基于至冬史料与原神设定集，回答你的提瓦特考据问题",
        icon: "compass",
        streamKind: "events",
        supportsUpload: false,
        supportsRegenerate: true,
        emptyIcon: "compass",
        emptyNote: "提瓦特见闻",
        emptyTitle: "向群玉阁提问",
        emptyCopy: "问一个关于提瓦特历史、人物或剧情的问题，我会优先依据本地资料库作答并标注来源。",
        steps: ["提出考据问题", "检索至冬史料与设定集", "给出带来源的回答"],
        placeholder: "问问提瓦特的历史、人物或剧情…",
        conversationLabel: "这段考据",
        newChatLabel: "新的问题",
        typingLabel: "正在翻阅史料…",
        processTitle: "考据过程",
        processRunningTitle: "正在考据…",
        notice: {
            prefix: "本地资料库已连接 · ",
            highlight: "至冬史料 / 设定集",
            suffix: "· 回答将标注来源",
        },
        imageAlt: "附件图片",
        defaultMessage: "根据资料库，至冬愚人众的女皇是谁？",
    },
};

// 输入区模式选择器的展示顺序：默认通用排第一。
export const AGENT_ORDER: AgentKey[] = ["general", "chef", "genshin"];

export const DEFAULT_AGENT: AgentKey = "general";

// AgentKey 运行时校验的单一事实源：新增模式只改 AGENTS，这里与归一化逻辑自动跟随。
const AGENT_KEY_SET = new Set<string>(Object.keys(AGENTS));

export function isAgentKey(value: unknown): value is AgentKey {
    return typeof value === "string" && AGENT_KEY_SET.has(value);
}
