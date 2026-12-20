"use client";

/**
 * 聊天状态容器：集中持有唯一的会话状态与各类 ref，供会话管理、消息流两个 hook 共享。
 * 本身不含业务逻辑，只负责状态与引用。
 */
import {useRef, useState} from "react";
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
}

export interface RenameSessionResult {
    ok: boolean;
    error?: string;
}

export const THREAD_STORAGE_KEY = "agent0_thread_id";
// 旧双 Agent 架构的 thread key：首次进入时迁移一次，避免丢失历史会话
const LEGACY_THREAD_KEYS = ["genshin_thread_id", "chef_thread_id"];
export const RENAME_TITLE_MAX_LENGTH = 60;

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
    chatRef.current = chat;
    // 身份切换时递增，丢弃上一身份遗留的会话列表/历史请求结果。
    const identityGenerationRef = useRef(0);
    // 切换会话/新建/删除时递增，丢弃已过期的历史请求结果。
    const historyRequestRef = useRef(0);
    // 会话列表/搜索请求序号，防止慢请求覆盖新结果。
    const sessionRequestRef = useRef(0);
    // 当前正在进行的流式请求控制器。
    const abortRef = useRef<AbortController | null>(null);
    const messageIdCounter = useRef(0);

    return {
        chat,
        setChat,
        chatRef,
        identityGenerationRef,
        historyRequestRef,
        sessionRequestRef,
        abortRef,
        messageIdCounter,
        readThreadId,
    };
}

export type ChatStore = ReturnType<typeof useChatStore>;
