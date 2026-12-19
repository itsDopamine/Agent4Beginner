"use client";

/**
 * 聊天消息组件：用户消息右对齐，助手消息直接排版在画布上。
 * 助手消息底部提供复制/重新生成操作，元信息区提供克制的「来源 N」入口。
 */
import {useEffect, useRef, useState} from "react";
import Image from "next/image";
import {
    BookOpen,
    Check,
    ChefHat,
    Compass,
    Copy,
    Loader2,
    RotateCcw,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {ProcessPanel} from "@/components/chat/ProcessPanel";
import {SourceItem} from "@/components/chat/SourceItem";
import {formatMessageTime, formatTokenCount} from "@/utils/format";
import type {Message, ProcessSource} from "@/types/chat";

interface ChatMessageProps {
    message: Message;
    assistantIcon?: "chef" | "compass";
    typingLabel?: string;
    imageAlt?: string;
    canRegenerate?: boolean;
    onRegenerate?: () => void;
}

function collectSources(message: Message): ProcessSource[] {
    if (!message.steps) return [];
    const result: ProcessSource[] = [];
    const seen = new Set<string>();
    for (const step of message.steps) {
        for (const source of step.sources ?? []) {
            const key = [
                source.source,
                source.location ?? "",
                source.url ?? "",
                source.page ?? "",
                source.snippet ?? "",
            ].join("|");
            if (seen.has(key)) continue;
            seen.add(key);
            result.push(source);
        }
    }
    return result;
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

export function ChatMessage({
    message,
    assistantIcon = "chef",
    typingLabel = "正在翻菜谱…",
    imageAlt = "食材照片",
    canRegenerate = false,
    onRegenerate,
}: ChatMessageProps) {
    const isUser = message.role === "user";
    const hasProcess = Boolean(
        message.thinking?.trim() || (message.steps && message.steps.length > 0)
    );
    const streaming = Boolean(message.loading || message.streaming);
    const time = formatMessageTime(message.timestamp);
    const sources = isUser ? [] : collectSources(message);
    const showActions =
        !isUser && (streaming || Boolean(message.content) || Boolean(canRegenerate));

    const [copied, setCopied] = useState(false);
    const [sourcesOpen, setSourcesOpen] = useState(false);
    const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    const popoverRef = useRef<HTMLDivElement>(null);
    const toggleRef = useRef<HTMLButtonElement>(null);

    useEffect(() => {
        return () => {
            if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
        };
    }, []);

    useEffect(() => {
        if (!sourcesOpen) return;
        const handlePointerDown = (event: MouseEvent) => {
            const target = event.target as Node;
            if (popoverRef.current?.contains(target) || toggleRef.current?.contains(target)) {
                return;
            }
            setSourcesOpen(false);
        };
        const handleKeyDown = (event: KeyboardEvent) => {
            if (event.key === "Escape") setSourcesOpen(false);
        };
        document.addEventListener("mousedown", handlePointerDown);
        document.addEventListener("keydown", handleKeyDown);
        return () => {
            document.removeEventListener("mousedown", handlePointerDown);
            document.removeEventListener("keydown", handleKeyDown);
        };
    }, [sourcesOpen]);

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
        <article className={`message ${isUser ? "message--user" : "message--assistant"}`}>
            {!isUser && (
                <div className="message__avatar" aria-hidden="true">
                    {streaming ? (
                        <Loader2 size={15} className="animate-spin"/>
                    ) : assistantIcon === "compass" ? (
                        <Compass size={15} strokeWidth={1.8}/>
                    ) : (
                        <ChefHat size={15} strokeWidth={1.8}/>
                    )}
                </div>
            )}

            <div className="message__content">
                {!isUser && <ProcessPanel message={message}/>}
                {!isUser && message.streaming && !message.content && !hasProcess && (
                    <span className="typing-label">{typingLabel}</span>
                )}
                <div className="message__bubble">
                    {message.imageUrl && (
                        <Image
                            src={message.imageUrl}
                            alt={imageAlt}
                            width={220}
                            height={220}
                            className="message__image"
                        />
                    )}
                    {isUser ? (
                        <p className="message__text">{message.content}</p>
                    ) : (
                        <div className="markdown-body">
                            <ReactMarkdown
                                remarkPlugins={[remarkGfm]}
                                components={{
                                    a: ({href, children}) => (
                                        <a
                                            href={href}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                        >
                                            {children}
                                        </a>
                                    ),
                                }}
                            >
                                {String(message.content || "")}
                            </ReactMarkdown>
                        </div>
                    )}
                </div>
                <div className="message__meta">
                    <span>{time}</span>
                    {!isUser && message.stopped && (
                        <span className="message__stopped">已停止</span>
                    )}
                    {!isUser && sources.length > 0 && (
                        <button
                            ref={toggleRef}
                            type="button"
                            className={`sources-toggle ${sourcesOpen ? "is-open" : ""}`}
                            onClick={() => setSourcesOpen((prev) => !prev)}
                            aria-expanded={sourcesOpen}
                            title="查看本次回答的来源"
                        >
                            <BookOpen size={11} strokeWidth={1.8}/>
                            <span>来源 {sources.length}</span>
                        </button>
                    )}
                    {!isUser && message.usage && (
                        <span
                            className="message__usage"
                            title={`本次回答累计 ${message.usage.calls} 次模型调用；输入 token 包含每轮完整上下文`}
                        >
                            <span>输入 {formatTokenCount(message.usage.inputTokens)}</span>
                            <span className="usage-divider">·</span>
                            <span>输出 {formatTokenCount(message.usage.outputTokens)}</span>
                            {message.usage.reasoningTokens > 0 && (
                                <>
                                    <span className="usage-divider">·</span>
                                    <span>
                                        思考 {formatTokenCount(message.usage.reasoningTokens)}
                                    </span>
                                </>
                            )}
                            <span className="usage-divider">·</span>
                            <span>合计 {formatTokenCount(message.usage.totalTokens)} tokens</span>
                            {message.usage.calls > 1 && (
                                <>
                                    <span className="usage-divider">·</span>
                                    <span>{message.usage.calls} 次调用</span>
                                </>
                            )}
                        </span>
                    )}
                </div>
                {!isUser && sourcesOpen && sources.length > 0 && (
                    <div className="sources-popover" ref={popoverRef}>
                        <ul className="source-list">
                            {sources.map((source, index) => (
                                <SourceItem
                                    key={`${source.source}-${source.location ?? ""}-${source.url ?? ""}-${index}`}
                                    source={source}
                                />
                            ))}
                        </ul>
                    </div>
                )}
                {showActions && (
                    <div className="message__actions">
                        <button
                            type="button"
                            className="message-action"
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
                                className="message-action"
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
}
