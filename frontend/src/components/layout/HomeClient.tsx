"use client";

/* eslint-disable react-hooks/refs -- 虚拟列表使用 TanStack Virtual 官方 API（containerRef /
   measureElement / getVirtualItems），这些 ref 需在 render 期读取以驱动测量与定位，
   React Compiler lint 无法识别该延迟测量模式。本文件自身已无 useRef，不会掩盖真实 ref 误用。 */

import {useCallback, useMemo, useState} from "react";
import dynamic from "next/dynamic";
import {ArrowDown, Loader2} from "lucide-react";
import {ChatInput} from "@/components/chat/ChatInput";
import {AgentGlyph} from "@/components/chat/AgentPicker";
import {ModeSwitchNotice} from "@/components/chat/ModeSwitchNotice";
import {AuthDialog} from "@/components/auth/AuthDialog";
import type {AuthMode} from "@/components/auth/AuthDialog";
import {EmptyState} from "@/components/layout/EmptyState";
import {AppSidebar} from "@/components/layout/AppSidebar";
import {WorkspaceHeader} from "@/components/layout/WorkspaceHeader";
import {useChat} from "@/hooks/useChat";
import {useChatAutoScroll} from "@/hooks/useChatAutoScroll";
import {AGENTS, DEFAULT_AGENT, isAgentKey} from "@/config/agents";
import {collectCitedSources} from "@/utils/citations";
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

// 顶栏统计：只数本次会话里被正文 [n] 实际引用过的来源，与回答下方的来源区口径一致。
function countSessionSources(messages: ReturnType<typeof useChat>["messages"]): number {
    const seen = new Set<string>();
    for (const message of messages) {
        if (message.role !== "assistant") continue;
        for (const item of collectCitedSources(message)) {
            seen.add(
                [
                    item.ref ?? "",
                    item.source,
                    item.location ?? "",
                    item.url ?? "",
                    item.page ?? "",
                ].join("|")
            );
        }
    }
    return seen.size;
}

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
        deepThinking,
        threadId,
        account,
        authReady,
        authBusy,
        setSelectedModel,
        setDeepThinking,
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
    // 会话中「已生效」的模式：取最后一条带 agent 标签的消息；空会话以默认模式为基线。
    // 切换模式但尚未发出新消息时，activeAgent 会领先于 appliedAgent，据此提示待生效。
    const appliedAgent = useMemo(() => {
        for (let i = messages.length - 1; i >= 0; i -= 1) {
            const agent = messages[i].agent;
            if (isAgentKey(agent)) return agent;
        }
        return DEFAULT_AGENT;
    }, [messages]);
    // 空会话没有「已生效模式」：选什么模式就是本次要用的模式，不该提示待生效。
    const modeChanged = messages.length > 0 && appliedAgent !== activeAgent;
    const {scrollRef, virtualizer, pinned, onScroll, resetFollow, scrollToLatest} = useChatAutoScroll(messages, threadId);
    const [sidebarOpen, setSidebarOpen] = useState(false);
    const [authOpen, setAuthOpen] = useState(false);
    const [authMode, setAuthMode] = useState<AuthMode>("login");
    const headerTitle = activeTitle || config.newChatLabel;
    const sourceCount = useMemo(() => countSessionSources(messages), [messages]);
    const lastTimestamp = messages.length > 0 ? messages[messages.length - 1].timestamp : undefined;

    const closeSidebar = useCallback(() => setSidebarOpen(false), []);
    const openAuth = useCallback((mode: AuthMode) => {
        setSidebarOpen(false);
        setAuthMode(mode);
        setAuthOpen(true);
    }, []);
    const closeAuth = useCallback(() => setAuthOpen(false), []);

    // 回到最新：平滑滚动到最新并恢复跟随。
    const handleScrollToBottom = useCallback(() => {
        scrollToLatest();
    }, [scrollToLatest]);

    const handleAgentChange = useCallback(
        (agent: AgentKey) => {
            setActiveAgent(agent);
        },
        [setActiveAgent]
    );

    const handleSelectSessionClick = useCallback(
        (targetThreadId: string) => {
            resetFollow();
            handleSelectSession(targetThreadId);
        },
        [handleSelectSession, resetFollow]
    );

    const handleNewChatClick = useCallback(() => {
        resetFollow();
        handleNewChat();
    }, [handleNewChat, resetFollow]);

    const confirmDeleteSession = useCallback(
        (targetThreadId: string) => {
            if (!window.confirm("删除这条历史会话？删除后聊天记录将无法恢复。")) return;
            if (targetThreadId === threadId) resetFollow();
            void handleDeleteSession(targetThreadId);
        },
        [handleDeleteSession, resetFollow, threadId]
    );

    const handleSendMessage = useCallback(
        (text: string, file?: File) => {
            // 恢复跟随：用户即使正停在历史消息，新提问也应跳回底部看回答。
            resetFollow();
            void handleSend(text, file);
        },
        [handleSend, resetFollow]
    );

    const handleRegenerateMessage = useCallback(() => {
        resetFollow();
        void handleRegenerate();
    }, [handleRegenerate, resetFollow]);

    const showScrollButton = !pinned && messages.length > 0 && !loadingHistory;
    // 用户停在上面且仍在生成时，用小红点提示有新内容
    const hasNewContent = !pinned && processing;

    return (
        <div className={`${cx(styles, "app-shell")} theme-app`}>
            <AppSidebar
                sessions={sessions}
                sessionQuery={sessionQuery}
                activeThreadId={threadId}
                processing={processing}
                open={sidebarOpen}
                account={account}
                authReady={authReady}
                authBusy={authBusy}
                onSelectSession={handleSelectSessionClick}
                onNewChat={handleNewChatClick}
                onDeleteSession={confirmDeleteSession}
                onRenameSession={handleRenameSession}
                onSessionQueryChange={setSessionQuery}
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
                    title={headerTitle}
                    config={config}
                    messageCount={messages.length}
                    sourceCount={sourceCount}
                    lastTimestamp={lastTimestamp}
                    processing={processing}
                    onOpenSidebar={() => setSidebarOpen(true)}
                    onNewChat={handleNewChatClick}
                />

                <div className={cx(styles, "workspace-body")}>
                    {config.notice && !loadingHistory && messages.length > 0 && (
                        <div className={cx(styles, "kb-strip-dock")}>
                            <div className={cx(styles, "kb-strip")}>
                                <span className={cx(styles, "kb-strip__dot")} aria-hidden="true"/>
                                <span>{config.notice.prefix}</span>
                                <span className={cx(styles, "kb-strip__source")}>{config.notice.highlight}</span>
                                <span>{config.notice.suffix}</span>
                            </div>
                        </div>
                    )}
                    <main
                        className={cx(styles, "workspace-main")}
                        ref={scrollRef}
                        onScroll={onScroll}
                    >
                        {loadingHistory ? (
                            <div className={cx(styles, "history-loading")} role="status">
                                <Loader2 size={16} className="animate-spin"/>
                                <span>正在翻开这段会话…</span>
                            </div>
                        ) : messages.length === 0 ? (
                            <EmptyState config={config}/>
                        ) : (
                            <>
                                <div className={cx(styles, "chat-column")}>
                                    <div className={cx(styles, "conversation-divider")}>
                                        <span className={cx(styles, "conversation-divider__label")}>
                                            <AgentGlyph icon={config.icon} size={12}/>
                                            {config.name}
                                            {activeTitle ? ` · ${activeTitle}` : ""}
                                        </span>
                                    </div>
                                </div>
                                <div
                                    ref={virtualizer.containerRef}
                                    className={cx(styles, "virtual-container")}
                                >
                                    {virtualizer.getVirtualItems().map((virtualItem) => {
                                        const index = virtualItem.index;
                                        const message = messages[index];
                                        const isLastAssistant =
                                            message.role === "assistant" &&
                                            index === messages.length - 1 &&
                                            !message.streaming;
                                        const messageAgent = isAgentKey(message.agent)
                                            ? message.agent
                                            : DEFAULT_AGENT;
                                        return (
                                            <div
                                                key={virtualItem.key}
                                                ref={virtualizer.measureElement}
                                                data-index={index}
                                                className={cx(styles, "virtual-row")}
                                            >
                                                <ChatMessage
                                                    message={message}
                                                    typingLabel={AGENTS[messageAgent].typingLabel}
                                                    imageAlt={AGENTS[messageAgent].imageAlt}
                                                    canRegenerate={
                                                        AGENTS[messageAgent].supportsRegenerate &&
                                                        !processing &&
                                                        isLastAssistant
                                                    }
                                                    onRegenerate={handleRegenerateMessage}
                                                />
                                            </div>
                                        );
                                    })}
                                </div>
                            </>
                        )}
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
                        {modeChanged && (
                            <ModeSwitchNotice
                                current={config}
                                applied={agents[appliedAgent]}
                                onRevert={() => handleAgentChange(appliedAgent)}
                            />
                        )}
                        <ChatInput
                            key={threadId}
                            onSend={handleSendMessage}
                            onStop={stopGeneration}
                            processing={processing}
                            selectedModel={selectedModel}
                            onModelChange={setSelectedModel}
                            deepThinking={deepThinking}
                            onDeepThinkingChange={setDeepThinking}
                            agent={activeAgent}
                            onAgentChange={handleAgentChange}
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
