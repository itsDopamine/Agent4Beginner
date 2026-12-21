"use client";

/**
 * 聊天消息组件：用户消息右对齐，助手消息直接排版在画布上。
 * 助手消息底部常驻展示来源卡片，并提供复制/重新生成操作。
 */
import {memo, useEffect, useMemo, useRef, useState} from "react";
import Image from "next/image";
import {Check, Copy, Loader2, RotateCcw} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {AGENTS, DEFAULT_AGENT, isAgentKey} from "@/config/agents";
import {AgentGlyph} from "@/components/chat/AgentPicker";
import {ProcessPanel} from "@/components/chat/ProcessPanel";
import {SourceList} from "@/components/chat/SourceList";
import {formatMessageTime, formatTokenCount} from "@/utils/format";
import {buildCitationDisplayMap, collectCitedSources, remarkCitations} from "@/utils/citations";
import type {AgentKey, Message} from "@/types/chat";
import styles from "./ChatMessage.module.css";
import {cx} from "@/utils/classes";

interface ChatMessageProps {
    message: Message;
    typingLabel?: string;
    imageAlt?: string;
    canRegenerate?: boolean;
    onRegenerate?: () => void;
}

function fallbackCopyText(text: string): boolean {
    if (typeof document === "undefined") return false;
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.top = "-9999px";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    let ok = false;
    try {
        ok = document.execCommand("copy");
    } catch {
        ok = false;
    }
    document.body.removeChild(textarea);
    return ok;
}

/**
 * 正文 markdown 渲染：只依赖定稿后的 content/displayMap，用 memo 隔离。
 * 流式期间改用纯文本，避免每个 token 都重新解析整段 markdown（O(n²) 卡顿）。
 */
const MarkdownBody = memo(function MarkdownBody({
    content,
    displayMap,
    messageId,
}: {
    content: string;
    displayMap: Map<number, number>;
    messageId: string;
}) {
    const remarkPlugins = useMemo(
        () => [remarkGfm, () => remarkCitations(displayMap, messageId)],
        [displayMap, messageId]
    );
    return (
        <div className={cx(styles, "markdown-body")}>
            <ReactMarkdown
                remarkPlugins={remarkPlugins}
                components={{
                    a: ({href, children}) => {
                        // 引用徽标是指向来源卡片的锚点，不按外链处理。
                        if (href?.startsWith("#source-")) {
                            return (
                                <a
                                    href={href}
                                    className={cx(styles, "citation-ref")}
                                    title="跳转到参考来源"
                                >
                                    {children}
                                </a>
                            );
                        }
                        return (
                            <a href={href} target="_blank" rel="noopener noreferrer">
                                {children}
                            </a>
                        );
                    },
                }}
            >
                {content}
            </ReactMarkdown>
        </div>
    );
});

export const ChatMessage = memo(function ChatMessage({
    message,
    typingLabel = "正在思考…",
    imageAlt = "附件图片",
    canRegenerate = false,
    onRegenerate,
}: ChatMessageProps) {
    const isUser = message.role === "user";
    const hasProcess = Boolean(
        message.thinking?.trim() || (message.steps && message.steps.length > 0)
    );
    const streaming = Boolean(message.loading || message.streaming);
    const time = formatMessageTime(message.timestamp);
    // 参考来源由模型在正文里的 [n] 引用驱动：没引用就不显示。
    // 正文还在流式输出时不展示来源区，避免引用未定稿时卡片提前出现、序号跳动。
    const sources = isUser || streaming ? [] : collectCitedSources(message);
    // 展示序号按正文引用顺序重编，正文徽标与来源卡片共用，消除跳号。
    const displayMap = buildCitationDisplayMap(message);
    // 历史消息可能带旧模式 key（如改名前的 lore）；非法值回退到默认，避免 AGENTS[key] 为 undefined 导致整页崩溃
    const agentKey: AgentKey = isAgentKey(message.agent) ? message.agent : DEFAULT_AGENT;
    const agentConfig = AGENTS[agentKey];
    const showActions =
        !isUser && (streaming || Boolean(message.content) || Boolean(canRegenerate));

    const [copied, setCopied] = useState(false);
    const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

    useEffect(() => {
        return () => {
            if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
        };
    }, []);

    const handleCopy = async () => {
        if (streaming || !message.content) return;
        let ok = false;
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(message.content);
                ok = true;
            }
        } catch {
            ok = false;
        }
        if (!ok) ok = fallbackCopyText(message.content);
        if (!ok) return;
        setCopied(true);
        if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
        copyTimerRef.current = setTimeout(() => setCopied(false), 1800);
    };

    return (
        <article className={cx(styles, "message", isUser && "message--user")}>
            {!isUser && (
                <div className={cx(styles, "message__avatar")} aria-hidden="true">
                    {streaming ? (
                        <Loader2 size={15} className={cx(styles, "animate-spin")}/>
                    ) : (
                        <AgentGlyph icon={agentConfig.icon} size={15}/>
                    )}
                </div>
            )}

            <div className={cx(styles, "message__content")}>
                {!isUser && message.content && (
                    <div className={cx(styles, "agent-label")}>{agentConfig.name}</div>
                )}
                {!isUser && (
                    <ProcessPanel
                        message={message}
                        processTitle={agentConfig.processTitle}
                        processRunningTitle={agentConfig.processRunningTitle}
                    />
                )}
                {!isUser && message.streaming && !message.content && !hasProcess && (
                    <span className={cx(styles, "typing-label")}>{typingLabel}</span>
                )}
                <div className={cx(styles, "message__bubble")}>
                    {message.imageUrl && (
                        <Image
                            src={message.imageUrl}
                            alt={imageAlt}
                            width={220}
                            height={220}
                            className={cx(styles, "message__image")}
                        />
                    )}
                    {isUser ? (
                        <p className={cx(styles, "message__text")}>{message.content}</p>
                    ) : streaming ? (
                        // 流式期间直接渲染纯文本：每个 token 都重新解析整段 markdown 会造成 O(n²) 卡顿。
                        // 定稿后再切回 MarkdownBody（含引用徽标），兼顾流畅度与最终排版。
                        <p className={cx(styles, "message__text")}>{String(message.content || "")}</p>
                    ) : (
                        <MarkdownBody
                            content={String(message.content || "")}
                            displayMap={displayMap}
                            messageId={message.id}
                        />
                    )}
                </div>
                <div className={cx(styles, "message__meta")}>
                    <span>{time}</span>
                    <span className={cx(styles, "agent-badge")} title={agentConfig.name}>
                        <AgentGlyph icon={agentConfig.icon} size={11}/>
                        {agentConfig.shortName}
                    </span>
                    {!isUser && message.model && (
                        <span className={cx(styles, "model-badge")} title={`处理模型：${message.model}`}>
                            {message.model}
                        </span>
                    )}
                    {!isUser && message.stopped && (
                        <span className={cx(styles, "message__stopped")}>已停止</span>
                    )}
                    {!isUser && message.usage && (
                        <span
                            className={cx(styles, "message__usage")}
                            title={`本次回答累计 ${message.usage.calls} 次模型调用；输入 token 包含每轮完整上下文`}
                        >
                            <span>输入 {formatTokenCount(message.usage.inputTokens)}</span>
                            <span className={cx(styles, "usage-divider")}>·</span>
                            <span>输出 {formatTokenCount(message.usage.outputTokens)}</span>
                            {message.usage.reasoningTokens > 0 && (
                                <>
                                    <span className={cx(styles, "usage-divider")}>·</span>
                                    <span>
                                        思考 {formatTokenCount(message.usage.reasoningTokens)}
                                    </span>
                                </>
                            )}
                            <span className={cx(styles, "usage-divider")}>·</span>
                            <span>合计 {formatTokenCount(message.usage.totalTokens)} tokens</span>
                            {message.usage.calls > 1 && (
                                <>
                                    <span className={cx(styles, "usage-divider")}>·</span>
                                    <span>{message.usage.calls} 次调用</span>
                                </>
                            )}
                        </span>
                    )}
                </div>
                {!isUser && sources.length > 0 && (
                    <div className={cx(styles, "sources-strip")}>
                        <SourceList
                            sources={sources}
                            variant="strip"
                            displayMap={displayMap}
                            anchorPrefix={message.id}
                        />
                    </div>
                )}
                {showActions && (
                    <div className={cx(styles, "message__actions")}>
                        <button
                            type="button"
                            className={cx(styles, "message-action")}
                            onClick={handleCopy}
                            disabled={streaming || !message.content}
                            title="复制回答"
                        >
                            {copied ? (
                                <Check size={12} strokeWidth={2}/>
                            ) : (
                                <Copy size={12} strokeWidth={1.8}/>
                            )}
                            <span aria-live="polite">{copied ? "已复制" : "复制"}</span>
                        </button>
                        {canRegenerate && onRegenerate && (
                            <button
                                type="button"
                                className={cx(styles, "message-action")}
                                onClick={onRegenerate}
                                title="重新生成回答"
                            >
                                <RotateCcw size={12} strokeWidth={1.8}/>
                                <span>重新生成</span>
                            </button>
                        )}
                    </div>
                )}
            </div>
        </article>
    );
});
