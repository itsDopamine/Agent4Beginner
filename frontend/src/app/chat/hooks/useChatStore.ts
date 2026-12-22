"use client";

/**
 * 聊天状态容器：集中持有唯一的会话状态与各类 ref，供会话管理、消息流两个 hook 共享。
 * 本身不含业务逻辑，只负责状态与引用。
 */
import {useEffect, useRef, useState} from "react";
import {readStorage, writeStorage} from "@/utils/storage";
import type {ChatSession, Message} from "@/types/chat";

export interface ChatState {
    sessions: ChatSession[];
    messages: Message[];
    threadId: string;
    activeTitle: string;
    selectedModel: string;
    processing: boolean;
    loadingHistory: boolean;
    sessionQuery: string;
    // 深度思考开关：默认开启，用户自主选择是否让模型先推理再回答
    deepThinking: boolean;
}

export interface RenameSessionResult {
    ok: boolean;
    error?: string;
}

export const THREAD_STORAGE_KEY = "agent0_thread_id";
export const DEEP_THINKING_STORAGE_KEY = "agent0_deep_thinking";
// 旧双 Agent 架构的 thread key：首次进入时迁移一次，避免丢失历史会话
const LEGACY_THREAD_KEYS = ["genshin_thread_id", "chef_thread_id"];
export const RENAME_TITLE_MAX_LENGTH = 60;

function readDeepThinking(): boolean {
    const raw = readStorage(DEEP_THINKING_STORAGE_KEY);
    return raw !== "false";
}

function emptyState(): ChatState {
    return {
        sessions: [],
        messages: [],
        threadId: "",
        activeTitle: "",
        selectedModel: "",
        processing: false,
        loadingHistory: false,
        sessionQuery: "",
        deepThinking: readDeepThinking(),
    };
}

function readThreadId(): string {
    const current = readStorage(THREAD_STORAGE_KEY);
    if (current) return current;
    for (const key of LEGACY_THREAD_KEYS) {
        const legacy = readStorage(key);
        if (legacy) {
            writeStorage(THREAD_STORAGE_KEY, legacy);
            return legacy;
        }
    }
    return "";
}

export function useChatStore() {
    const [chat, setChat] = useState<ChatState>(emptyState);
    const chatRef = useRef(chat);
    // React Compiler 不允许在渲染期写 ref（"Cannot access refs during render"）。
    // 改为在 effect 里同步最新状态：读取方都是事件回调 / 异步回调，运行在 effect 之后，
    // 拿到的仍是最新值；useChat 里读 processing 的那个 effect 声明在本 hook 之后，同样在同步之后。
    useEffect(() => {
        chatRef.current = chat;
    }, [chat]);
    // 身份切换时递增，丢弃上一身份遗留的会话列表/历史请求结果。
    const identityGenerationRef = useRef(0);
    // 切换会话/新建/删除时递增，丢弃已过期的历史请求结果。
    const historyRequestRef = useRef(0);
    // 会话列表/搜索请求序号，防止慢请求覆盖新结果。
    const sessionRequestRef = useRef(0);
    // 当前正在进行的流式请求控制器。
    const abortRef = useRef<AbortController | null>(null);
    const messageIdCounterRef = useRef(0);

    return {
        chat,
        setChat,
        chatRef,
        identityGenerationRef,
        historyRequestRef,
        sessionRequestRef,
        abortRef,
        messageIdCounterRef,
        readThreadId,
    };
}

export type ChatStore = ReturnType<typeof useChatStore>;
