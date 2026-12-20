"use client";

import {useCallback, useEffect, useRef, useState} from "react";
import dynamic from "next/dynamic";
import {ArrowDown, Loader2} from "lucide-react";
import {ChatInput} from "@/components/chat/ChatInput";
import {AuthDialog} from "@/components/auth/AuthDialog";
import type {AuthMode} from "@/components/auth/AuthDialog";
import {EmptyState} from "@/components/layout/EmptyState";
import {AppSidebar} from "@/components/layout/AppSidebar";
import {WorkspaceHeader} from "@/components/layout/WorkspaceHeader";
import {useChat} from "@/hooks/useChat";
import styles from "./HomeClient.module.css";
import {cx} from "@/utils/classes";
import type {AgentKey} from "@/types/chat";

// Markdown 渲染依赖（react-markdown / remark-gfm）按需加载，空会话首屏不引入。
const ChatMessage = dynamic(
    () => import("@/components/chat/ChatMessage").then((module) => module.ChatMessage),
    {
        ssr: false,
        loading: () => (
            <div className={cx(styles, "message-skeleton")} aria-hidden="true">
                <span className={cx(styles, "message-skeleton__avatar")}/>
                <span className={cx(styles, "message-skeleton__lines")}/>
            </div>
        ),
    }
);

const NEAR_BOTTOM_THRESHOLD = 80;

export function HomeClient() {
    const {
        activeAgent,
        setActiveAgent,
        agents,
        sessions,
        sessionQuery,
        messages,
        activeTitle,
        processing,
        loadingHistory,
        selectedModel,
        threadId,
        account,
        authReady,
        authBusy,
        setSelectedModel,
        setSessionQuery,
        handleSend,
        handleNewChat,
        handleSelectSession,
        handleDeleteSession,
        handleRenameSession,
        handleRegenerate,
        stopGeneration,
        handleLogin,
        handleRegister,
        handleLogout,
    } = useChat();

    const config = agents[activeAgent];
    const scrollRef = useRef<HTMLElement>(null);
    const isNearBottomRef = useRef(true);
    const forceScrollRef = useRef(true);
    const lastScrollTopRef = useRef(0);
    const [isNearBottom, setIsNearBottom] = useState(true);
    const [sidebarOpen, setSidebarOpen] = useState(false);
    const [authOpen, setAuthOpen] = useState(false);
    const [authMode, setAuthMode] = useState<AuthMode>("login");
    const headerTitle = activeTitle || config.newChatLabel;

    const closeSidebar = useCallback(() => setSidebarOpen(false), []);
    const openAuth = useCallback((mode: AuthMode) => {
        setSidebarOpen(false);
        setAuthMode(mode);
        setAuthOpen(true);
    }, []);
    const closeAuth = useCallback(() => setAuthOpen(false), []);

    const scrollToBottom = useCallback((smooth = false) => {
        const element = scrollRef.current;
        if (!element) return;
        const prefersReducedMotion =
            typeof window !== "undefined" &&
            window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        element.scrollTo({
            top: element.scrollHeight,
            behavior: smooth && !prefersReducedMotion ? "smooth" : "auto",
        });
    }, []);

    const resetScrollFollow = useCallback(() => {
        forceScrollRef.current = true;
        isNearBottomRef.current = true;
        setIsNearBottom(true);
    }, []);

    const handleScrollToBottom = useCallback(() => {
        scrollToBottom(true);
        isNearBottomRef.current = true;
        setIsNearBottom(true);
    }, [scrollToBottom]);

    const handleScroll = useCallback(() => {
        const element = scrollRef.current;
        if (!element) return;
        const currentTop = element.scrollTop;
        const previousTop = lastScrollTopRef.current;
        lastScrollTopRef.current = currentTop;
        const distance = element.scrollHeight - currentTop - element.clientHeight;
        if (distance <= NEAR_BOTTOM_THRESHOLD) {
            if (!isNearBottomRef.current) {
                isNearBottomRef.current = true;
                setIsNearBottom(true);
            }
            return;
        }
        // 只有用户主动向上滚动才暂停跟随；程序化滚动触发的 scroll 事件在内容增高后
        // 可能暂时超出阈值，不能据此关闭跟随。
        if (currentTop < previousTop - 1 && isNearBottomRef.current) {
            isNearBottomRef.current = false;
            setIsNearBottom(false);
        }
    }, []);

    // 仅当用户位于底部附近（或强制回到底部）时才跟随新内容，向上滚动后暂停跟随。
    useEffect(() => {
        if (loadingHistory) return;
        const element = scrollRef.current;
        if (!element) return;
        // 用户已向上滚动但 scroll 事件尚未处理时，不要抢先把视图拉回底部
        if (!forceScrollRef.current && element.scrollTop < lastScrollTopRef.current - 1) {
            return;
        }
        if (forceScrollRef.current || isNearBottomRef.current) {
            forceScrollRef.current = false;
            element.scrollTop = element.scrollHeight;
            lastScrollTopRef.current = element.scrollTop;
        }
    }, [messages, loadingHistory, activeAgent, threadId]);

    const handleAgentChange = useCallback(
        (agent: AgentKey) => {
            resetScrollFollow();
            setActiveAgent(agent);
            setSidebarOpen(false);
        },
        [resetScrollFollow, setActiveAgent]
    );

    const handleSelectSessionClick = useCallback(
        (targetThreadId: string) => {
            resetScrollFollow();
            handleSelectSession(activeAgent, targetThreadId);
        },
        [activeAgent, handleSelectSession, resetScrollFollow]
    );

    const handleNewChatClick = useCallback(() => {
        resetScrollFollow();
        handleNewChat(activeAgent);
    }, [activeAgent, handleNewChat, resetScrollFollow]);

    const confirmDeleteSession = useCallback(
        (targetThreadId: string) => {
            if (!window.confirm("删除这条历史会话？删除后聊天记录将无法恢复。")) return;
            if (targetThreadId === threadId) resetScrollFollow();
            void handleDeleteSession(activeAgent, targetThreadId);
        },
        [activeAgent, handleDeleteSession, resetScrollFollow, threadId]
    );

    const handleSendMessage = useCallback(
        (text: string, file?: File) => {
            forceScrollRef.current = true;
            void handleSend(activeAgent, text, file);
        },
        [activeAgent, handleSend]
    );

    const handleRegenerateMessage = useCallback(() => {
        forceScrollRef.current = true;
        void handleRegenerate(activeAgent);
    }, [activeAgent, handleRegenerate]);

    const showScrollButton = !isNearBottom && messages.length > 0 && !loadingHistory;
    // 用户停在上面且仍在生成时，用小红点提示有新内容
    const hasNewContent = !isNearBottom && processing;

    return (
        <div className={`${cx(styles, "app-shell")} ${config.themeClass}`}>
            <AppSidebar
                key={activeAgent}
                activeAgent={activeAgent}
                agents={agents}
                sessions={sessions}
                sessionQuery={sessionQuery}
                activeThreadId={threadId}
                processing={processing}
                open={sidebarOpen}
                account={account}
                authReady={authReady}
                authBusy={authBusy}
                onSelectAgent={handleAgentChange}
                onSelectSession={handleSelectSessionClick}
                onNewChat={handleNewChatClick}
                onDeleteSession={confirmDeleteSession}
                onRenameSession={(targetThreadId, title) =>
                    handleRenameSession(activeAgent, targetThreadId, title)
                }
                onSessionQueryChange={(query) => setSessionQuery(activeAgent, query)}
                onOpenAuth={openAuth}
                onLogout={handleLogout}
                onClose={closeSidebar}
            />

            {sidebarOpen && (
                <div
                    className={cx(styles, "sidebar-scrim")}
                    onClick={closeSidebar}
                    aria-hidden="true"
                />
            )}

            <section className={cx(styles, "workspace")}>
                <WorkspaceHeader
                    config={config}
                    title={headerTitle}
                    processing={processing}
                    onOpenSidebar={() => setSidebarOpen(true)}
                    onNewChat={handleNewChatClick}
                />

                <div className={cx(styles, "workspace-body")}>
                    <main
                        className={cx(styles, "workspace-main")}
                        ref={scrollRef}
                        onScroll={handleScroll}
                    >
                        <div className={cx(styles, "chat-column")}>
                            {loadingHistory ? (
                                <div className={cx(styles, "history-loading")} role="status">
                                    <Loader2 size={16} className="animate-spin"/>
                                    <span>正在翻开这段会话…</span>
                                </div>
                            ) : messages.length === 0 ? (
                                <EmptyState config={config}/>
                            ) : (
                                <div className={cx(styles, "message-list")}>
                                    <div className={cx(styles, "conversation-divider")}>
                                        {config.conversationLabel}
                                    </div>
                                    {messages.map((message, index) => {
                                        const isLastAssistant =
                                            message.role === "assistant" &&
                                            index === messages.length - 1 &&
                                            !message.streaming;
                                        return (
                                            <ChatMessage
                                                key={message.id}
                                                message={message}
                                                assistantIcon={
                                                    activeAgent === "chef" ? "chef" : "compass"
                                                }
                                                typingLabel={config.typingLabel}
                                                imageAlt={
                                                    activeAgent === "chef"
                                                        ? "食材照片"
                                                        : "附件图片"
                                                }
                                                canRegenerate={
                                                    activeAgent === "genshin" &&
                                                    !processing &&
                                                    isLastAssistant
                                                }
                                                onRegenerate={handleRegenerateMessage}
                                            />
                                        );
                                    })}
                                </div>
                            )}
                        </div>
                    </main>

                    {showScrollButton && (
                        <button
                            type="button"
                            className={cx(
                                styles,
                                "scroll-to-bottom",
                                hasNewContent && "has-update"
                            )}
                            onClick={handleScrollToBottom}
                            aria-label="回到最新消息"
                        >
                            <ArrowDown size={14} strokeWidth={2}/>
                            <span>回到最新</span>
                            {hasNewContent && (
                                <span
                                    className={cx(styles, "scroll-to-bottom__dot")}
                                    aria-hidden="true"
                                />
                            )}
                        </button>
                    )}
                </div>

                <div className={cx(styles, "composer-dock")}>
                    <div className={cx(styles, "composer-inner")}>
                        <ChatInput
                            key={`${activeAgent}:${threadId}`}
                            onSend={handleSendMessage}
                            onStop={() => stopGeneration(activeAgent)}
                            processing={processing}
                            selectedModel={selectedModel}
                            onModelChange={(model) => setSelectedModel(activeAgent, model)}
                            agent={activeAgent}
                            placeholder={config.placeholder}
                            uploadLabel={config.uploadLabel}
                            allowUpload={Boolean(config.uploadLabel)}
                        />
                    </div>
                </div>
            </section>

            {authOpen && (
                <AuthDialog
                    mode={authMode}
                    busy={authBusy}
                    onModeChange={setAuthMode}
                    onClose={closeAuth}
                    onLogin={handleLogin}
                    onRegister={handleRegister}
                />
            )}
        </div>
    );
}
