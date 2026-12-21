"use client";

/**
 * 聊天域状态容器：会话、消息、当前模式、侧栏开关。
 * 挂在 root layout 跨路由常驻（设置页也读同一份会话状态）；页面只从 useChatApp() 读，
 * 不各自持有 useChat。账号态由独立的 AuthProvider 管理。
 */
import {createContext, useContext} from "react";
import type {ReactNode} from "react";
import {useChat} from "@/app/chat/hooks/useChat";

type ChatApi = ReturnType<typeof useChat>;

const ChatContext = createContext<ChatApi | null>(null);

export function ChatProvider({children}: {children: ReactNode}) {
    const chat = useChat();
    return <ChatContext.Provider value={chat}>{children}</ChatContext.Provider>;
}

export function useChatApp(): ChatApi {
    const context = useContext(ChatContext);
    if (!context) throw new Error("useChatApp 必须在 ChatProvider 内使用");
    return context;
}
