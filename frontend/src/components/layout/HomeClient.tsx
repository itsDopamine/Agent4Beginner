"use client";

import {useCallback, useEffect, useRef, useState} from "react";
import dynamic from "next/dynamic";
import {Loader2} from "lucide-react";
import {ChatInput} from "@/components/chat/ChatInput";
import {EmptyState} from "@/components/layout/EmptyState";
import {AppSidebar} from "@/components/layout/AppSidebar";
import {WorkspaceHeader} from "@/components/layout/WorkspaceHeader";
import {useChat} from "@/hooks/useChat";
import type {AgentKey} from "@/types/chat";

// Markdown 渲染依赖（react-markdown / remark-gfm）按需加载，空会话首屏不引入。
const ChatMessage = dynamic(
    () => import("@/components/chat/ChatMessage").then((module) => module.ChatMessage),
    {
        ssr: false,
        loading: () => (
            <div className="message-skeleton" aria-hidden="true">
                <span className="message-skeleton__avatar"/>
                <span className="message-skeleton__lines"/>
            </div>
        ),
    }
);

export function HomeClient() {
    const {
        activeAgent,
        setActiveAgent,
        agents,
        sessions,
        messages,
        processing,
        loadingHistory,
        selectedModel,
        threadId,
        setSelectedModel,
        handleSend,
        handleNewChat,
        handleSelectSession,
        handleDeleteSession,
    } = useChat();

    const config = agents[activeAgent];
    const messagesEndRef = useRef<HTMLDivElement>(null);
    const [sidebarOpen, setSidebarOpen] = useState(false);
    const activeSession = sessions.find((session) => session.threadId === threadId);
    const headerTitle = activeSession?.title ?? config.newChatLabel;

    const closeSidebar = useCallback(() => setSidebarOpen(false), []);

    const handleAgentChange = useCallback(
        (agent: AgentKey) => {
            setActiveAgent(agent);
            setSidebarOpen(false);
        },
        [setActiveAgent]
    );

    const confirmDeleteSession = useCallback(
        (targetThreadId: string) => {
            if (!window.confirm("删除这条历史会话？删除后聊天记录将无法恢复。")) return;
            void handleDeleteSession(activeAgent, targetThreadId);
        },
        [activeAgent, handleDeleteSession]
    );

    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({
            behavior: processing ? "auto" : "smooth",
            block: "end",
        });
    }, [messages, threadId, activeAgent, processing]);

    return (
        <div className={`app-shell ${config.themeClass}`}>
            <AppSidebar
                key={activeAgent}
                activeAgent={activeAgent}
                agents={agents}
                sessions={sessions}
                activeThreadId={threadId}
                processing={processing}
                open={sidebarOpen}
                onSelectAgent={handleAgentChange}
                onSelectSession={(targetThreadId) => handleSelectSession(activeAgent, targetThreadId)}
                onNewChat={() => handleNewChat(activeAgent)}
                onDeleteSession={confirmDeleteSession}
                onClose={closeSidebar}
            />

            {sidebarOpen && (
                <div className="sidebar-scrim" onClick={closeSidebar} aria-hidden="true"/>
            )}

            <section className="workspace">
                <WorkspaceHeader
                    config={config}
                    title={headerTitle}
                    processing={processing}
                    onOpenSidebar={() => setSidebarOpen(true)}
                    onNewChat={() => handleNewChat(activeAgent)}
                />

                <main className="workspace-main">
                    <div className="chat-column">
                        {loadingHistory ? (
                            <div className="history-loading" role="status">
                                <Loader2 size={16} className="animate-spin"/>
                                <span>正在翻开这段会话…</span>
                            </div>
                        ) : messages.length === 0 ? (
                            <EmptyState config={config}/>
                        ) : (
                            <div className="message-list">
                                <div className="conversation-divider">
                                    {config.conversationLabel}
                                </div>
                                {messages.map((message) => (
                                    <ChatMessage
                                        key={message.id}
                                        message={message}
                                        assistantIcon={activeAgent === "chef" ? "chef" : "compass"}
                                        typingLabel={config.typingLabel}
                                        imageAlt={activeAgent === "chef" ? "食材照片" : "参考资料图片"}
                                    />
                                ))}
                                <div ref={messagesEndRef}/>
                            </div>
                        )}
                    </div>
                </main>

                <div className="composer-dock">
                    <div className="composer-inner">
                        <ChatInput
                            key={`${activeAgent}:${threadId}`}
                            onSend={(text, file) => handleSend(activeAgent, text, file)}
                            selectedModel={selectedModel}
                            onModelChange={(model) => setSelectedModel(activeAgent, model)}
                            disabled={processing}
                            agent={activeAgent}
                            placeholder={config.placeholder}
                            uploadLabel={config.uploadLabel}
                        />
                    </div>
                </div>
            </section>
        </div>
    );
}
