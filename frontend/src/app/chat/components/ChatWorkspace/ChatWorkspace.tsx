"use client";

/* eslint-disable react-hooks/refs -- 虚拟列表使用 TanStack Virtual 官方 API，ref 需在 render 期读取驱动测量 */

import {useCallback, useMemo} from "react";
import dynamic from "next/dynamic";
import {ArrowDown, Loader2} from "lucide-react";
import {ChatInput} from "@/app/chat/components/ChatInput";
import {AgentGlyph} from "@/app/chat/components/AgentPicker";
import {ModeSwitchNotice} from "@/app/chat/components/ModeSwitchNotice";
import {EmptyState} from "@/app/chat/components/EmptyState";
import {WorkspaceHeader} from "@/app/chat/components/WorkspaceHeader";
import {useChatApp} from "@/app/chat/ChatProvider";
import {useAutoScroll} from "@/hooks/useAutoScroll";
import {AGENTS, DEFAULT_AGENT, isAgentKey} from "@/config/agents";
import {collectCitedSources} from "@/app/chat/utils/citations";
import styles from "./ChatWorkspace.module.css";
import {cx} from "@/utils/classes";
import type {Message} from "@/types/chat";

const ChatMessage = dynamic(
    () => import("@/app/chat/components/ChatMessage").then((module) => module.ChatMessage),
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

/** 顶栏统计：只数本次会话里被正文 [n] 实际引用过的来源，与回答下方的来源区口径一致。 */
function countSessionSources(messages: Message[]): number {
    const seen = new Set<string>();
    for (const message of messages) {
        if (message.role !== "assistant") continue;
        for (const item of collectCitedSources(message)) {
            seen.add(
                [item.ref ?? "", item.source, item.location ?? "", item.url ?? "", item.page ?? ""].join("|")
            );
        }
    }
    return seen.size;
}

export function ChatWorkspace() {
    const {
        activeAgent,
        setActiveAgent,
        agents,
        messages,
        activeTitle,
        processing,
        loadingHistory,
        selectedModel,
        deepThinking,
        threadId,
        openSidebar,
        setSelectedModel,
        setDeepThinking,
        handleSend,
        handleNewChat,
        handleRegenerate,
        stopGeneration,
    } = useChatApp();

    const config = agents[activeAgent];
    const appliedAgent = useMemo(() => {
        for (let i = messages.length - 1; i >= 0; i -= 1) {
            const agent = messages[i].agent;
            if (isAgentKey(agent)) return agent;
        }
        return DEFAULT_AGENT;
    }, [messages]);
    const modeChanged = messages.length > 0 && appliedAgent !== activeAgent;

    // 贴底触发键：最后一条 user 消息 id + threadId（属于业务，留在调用方计算）。
    const anchorKey = useMemo(() => {
        let lastUserId = "";
        for (const message of messages) {
            if (message.role === "user") lastUserId = message.id;
        }
        return `${lastUserId}|${threadId}`;
    }, [messages, threadId]);

    const {scrollRef, virtualizer, pinned, onScroll, resetFollow, scrollToLatest} = useAutoScroll(
        messages,
        {getItemKey: (message) => message.id, anchorKey}
    );

    const headerTitle = activeTitle || config.newChatLabel;
    const sourceCount = useMemo(() => countSessionSources(messages), [messages]);
    const lastTimestamp = messages.length > 0 ? messages[messages.length - 1].timestamp : undefined;

    const handleScrollToBottom = useCallback(() => scrollToLatest(), [scrollToLatest]);
    const handleAgentChange = useCallback(
        (agent: Parameters<typeof setActiveAgent>[0]) => setActiveAgent(agent),
        [setActiveAgent]
    );
    const handleNewChatClick = useCallback(() => {
        resetFollow();
        handleNewChat();
    }, [handleNewChat, resetFollow]);
    const handleSendMessage = useCallback(
        (text: string, file?: File) => {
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
    const hasNewContent = !pinned && processing;

    return (
        <section className={cx(styles, "workspace")}>
            <WorkspaceHeader
                title={headerTitle}
                config={config}
                messageCount={messages.length}
                sourceCount={sourceCount}
                lastTimestamp={lastTimestamp}
                processing={processing}
                onOpenSidebar={openSidebar}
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
                    className={cx(
                        styles,
                        "workspace-main",
                        messages.length === 0 && "workspace-main--empty"
                    )}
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
                            <div ref={virtualizer.containerRef} className={cx(styles, "virtual-container")}>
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
                        className={cx(styles, "scroll-to-bottom", hasNewContent && "has-update")}
                        onClick={handleScrollToBottom}
                        aria-label="回到最新消息"
                    >
                        <ArrowDown size={14} strokeWidth={2}/>
                        <span>回到最新</span>
                        {hasNewContent && (
                            <span className={cx(styles, "scroll-to-bottom__dot")} aria-hidden="true"/>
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
    );
}
