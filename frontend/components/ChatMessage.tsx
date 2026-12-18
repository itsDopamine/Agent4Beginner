/* eslint-disable @next/next/no-img-element -- 用户上传图来自外部 OSS，保持原始地址展示 */
/**
 * 聊天消息组件
 */
import {Message} from "@/types/chat";
import {Loader2, ChefHat, Compass} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {ProcessPanel} from "@/components/ProcessPanel";

function formatTokenCount(value: number): string {
    return value.toLocaleString("zh-CN");
}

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
    const time = new Date(message.timestamp).toLocaleTimeString("zh-CN", {
        hour: "2-digit",
        minute: "2-digit",
    });

    return (
        <div className={`message-row ${isUser ? "is-user" : ""}`}>
            <div className="message-group">
                <div className={`avatar ${isUser ? "avatar-user" : "avatar-assistant"}`} aria-hidden="true">
                    {isUser ? (
                        "我"
                    ) : message.loading || message.streaming ? (
                        <Loader2 size={16} className="animate-spin"/>
                    ) : assistantIcon === "compass" ? (
                        <Compass size={16} strokeWidth={1.8}/>
                    ) : (
                        <ChefHat size={16} strokeWidth={1.8}/>
                    )}
                </div>

                <div>
                    {!isUser && <ProcessPanel message={message}/>}
                    {!isUser && message.streaming && !message.content && !hasProcess && (
                        <span className="typing-label">{typingLabel}</span>
                    )}
                    <div className={`bubble ${isUser ? "" : "bubble-assistant"}`}>
                        {message.imageUrl && (
                            <img
                                src={message.imageUrl}
                                alt={imageAlt}
                                className="mb-2 max-w-48 rounded-lg border border-[var(--hairline)] object-cover"
                            />
                        )}
                        {isUser ? (
                            <p className="whitespace-pre-wrap">{message.content}</p>
                        ) : (
                            <div className="markdown-body">
                                <ReactMarkdown
                                    remarkPlugins={[remarkGfm]}
                                    components={{
                                        a: ({href, children}) => (
                                            <a href={href} target="_blank" rel="noopener noreferrer">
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
                    <div className="message-meta">
                        <span>{time}</span>
                        {!isUser && message.usage && (
                            <span
                                className="usage-meta"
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
                                <span>
                                    合计 {formatTokenCount(message.usage.totalTokens)} tokens
                                </span>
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
            </div>
        </div>
    );
}
