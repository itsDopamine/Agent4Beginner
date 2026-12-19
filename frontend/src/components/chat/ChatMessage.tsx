/**
 * 聊天消息组件：用户消息右对齐，助手消息直接排版在画布上。
 */
import Image from "next/image";
import {ChefHat, Compass, Loader2} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {ProcessPanel} from "@/components/chat/ProcessPanel";
import {formatMessageTime, formatTokenCount} from "@/utils/format";
import type {Message} from "@/types/chat";

interface ChatMessageProps {
    message: Message;
    assistantIcon?: "chef" | "compass";
    typingLabel?: string;
    imageAlt?: string;
}

export function ChatMessage({
    message,
    assistantIcon = "chef",
    typingLabel = "正在翻菜谱…",
    imageAlt = "食材照片",
}: ChatMessageProps) {
    const isUser = message.role === "user";
    const hasProcess = Boolean(
        message.thinking?.trim() || (message.steps && message.steps.length > 0)
    );
    const streaming = message.loading || message.streaming;
    const time = formatMessageTime(message.timestamp);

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
            </div>
        </article>
    );
}
