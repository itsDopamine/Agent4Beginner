"use client";

/**
 * 聊天消息组件：用户消息右对齐，助手消息直接排版在画布上。
 * 助手消息底部常驻展示来源卡片，并提供复制/重新生成操作。
 */
import {createElement, memo, useEffect, useMemo, useRef, useState} from "react";
import type {ComponentProps, ComponentType} from "react";
import Image from "next/image";
import {Bookmark, Check, ChevronDown, Copy, Loader2, RotateCcw} from "lucide-react";
import {Streamdown, defaultRemarkPlugins} from "streamdown/core";
import type {Components, ExtraProps} from "streamdown";
import {AGENTS, DEFAULT_AGENT, isAgentKey} from "@/config/agents";
import {AgentGlyph} from "@/app/chat/components/AgentPicker/AgentPicker";
import {ProcessPanel} from "@/components/ProcessPanel";
import {SourceItem} from "@/components/SourceItem";
import {formatMessageTime, formatTokenCount} from "@/utils/format";
import {buildCitationDisplayMap, buildCitationLinks, collectCitedSources, CITATION_TITLE_PREFIX, remarkCitations} from "@/app/chat/utils/citations";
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
 * Streamdown 默认给每个标签注入 Tailwind class 与 shadcn 设计变量，项目用的是
 * 手账风 CSS Modules（.markdown-body 后代选择器）。这里按标签名生成"剥离 className"
 * 的透传组件：保留 Streamdown 的流式分块 memo 与未闭合语法补齐，样式交回我们的 CSS。
 * 组件引用必须稳定（放模块顶层），否则每次 render 新引用会击穿 Streamdown 的 memo。
 */
type PlainProps = Record<string, unknown> & {children?: React.ReactNode};

function plain(tag: string): ComponentType<PlainProps> {
    return function Plain(props: PlainProps) {
        // 有意丢掉 Streamdown 注入的 className/node，样式交回手账风 CSS。
        const {className, node, children, ...rest} = props;
        void className;
        void node;
        return createElement(tag, rest, children);
    };
}

type AnchorProps = ComponentProps<"a"> & ExtraProps;

const PLAIN_TAGS = [
    "ol", "li", "ul", "hr", "strong", "h1", "h2", "h3", "h4", "h5", "h6",
    "table", "thead", "tbody", "tr", "th", "td", "blockquote", "code",
    "img", "pre", "sup", "sub", "p", "section", "div", "span", "em", "del",
] as const;

// 静态构造一次，避免每次 render 生成新组件引用。
const PLAIN_COMPONENTS: Components = Object.fromEntries(
    PLAIN_TAGS.map((tag) => [tag, plain(tag)])
) as Components;

/**
 * 正文 markdown 渲染：用 Streamdown 做流式优化（块级 memo + remend 补齐未闭合语法），
 * 通过 components 覆盖剥离其默认 Tailwind 样式，沿用项目手账风 CSS。
 * 引用徽标由 remarkCitations 生成锚点，a 标签单独渲染以套用手账风样式。
 */
const MarkdownBody = memo(function MarkdownBody({
    content,
    links,
    streaming,
}: {
    content: string;
    links: Map<number, import("@/app/chat/utils/citations").CitationLink>;
    streaming: boolean;
}) {
    // 传自定义 remarkPlugins 会覆盖 Streamdown 默认的 GFM 插件（表格/删除线等失效），
    // 必须把默认插件一并展开，再追加引用插件。数组与工厂都需稳定引用避免击穿 memo。
    const remarkPlugins = useMemo(
        () => [...Object.values(defaultRemarkPlugins), () => remarkCitations(links)],
        [links]
    );
    const components = useMemo<Components>(
        () => ({
            ...PLAIN_COMPONENTS,
            a: (props: AnchorProps) => {
                const {href, children, node, ...rest} = props;
                // Streamdown 不把 mdast 的 hProperties 展开到顶层 props，但 hast
                // node.properties.title 可靠透传；引用徽标由 remarkCitations 注入带前缀的 title，
                // 据此识别（className 不透传，不能靠它判断）。
                const nodeProps = (node as {properties?: Record<string, unknown>} | undefined)?.properties ?? {};
                const rawTitle = typeof nodeProps.title === "string" ? nodeProps.title : "";
                if (rawTitle.startsWith(CITATION_TITLE_PREFIX)) {
                    const body = rawTitle.slice(CITATION_TITLE_PREFIX.length);
                    const plain = body.startsWith("plain|");
                    const title = body.slice(body.indexOf("|") + 1);
                    // 无外链的本地资料库来源：不可点击徽标，hover 显示来源信息。
                    if (plain) {
                        return (
                            <span className={cx(styles, "citation-ref", "citation-ref--plain")} title={title}>
                                {children}
                            </span>
                        );
                    }
                    // 有外链：手账风徽标，新窗口打开原文。
                    return (
                        <a
                            href={href}
                            className={cx(styles, "citation-ref")}
                            title={title}
                            target="_blank"
                            rel="noopener noreferrer"
                        >
                            {children}
                        </a>
                    );
                }
                return (
                    <a href={href} target="_blank" rel="noopener noreferrer" {...rest}>
                        {children}
                    </a>
                );
            },
        }),
        []
    );
    return (
        <div className={cx(styles, "markdown-body")}>
            <Streamdown
                mode={streaming ? "streaming" : "static"}
                isAnimating={streaming}
                remarkPlugins={remarkPlugins}
                components={components}
                urlTransform={(url) => url}
            >
                {content}
            </Streamdown>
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
    // 展示序号按正文引用顺序重编，来源卡片用它显示连续序号，消除跳号。
    // 传最小对象并精确声明依赖，避免每个 token 都让 Map 重建、击穿下游 memo。
    const displayMap = useMemo(
        () => buildCitationDisplayMap({content: message.content, steps: message.steps}),
        [message.content, message.steps]
    );
    // 正文引用徽标的外链信息：有 url 跳原文、无 url 显示来源提示。
    // 只在定稿（非流式）时计算——流式期间不展示来源，徽标也不该提前成型。
    const citationLinks = useMemo(
        () => buildCitationLinks({content: message.content, steps: message.steps}),
        [message.content, message.steps]
    );
    // 历史消息可能带旧模式 key（如改名前的 lore）；非法值回退到默认，避免 AGENTS[key] 为 undefined 导致整页崩溃
    const agentKey: AgentKey = isAgentKey(message.agent) ? message.agent : DEFAULT_AGENT;
    const agentConfig = AGENTS[agentKey];
    const showActions =
        !isUser && (streaming || Boolean(message.content) || Boolean(canRegenerate));

    const [copied, setCopied] = useState(false);
    const [sourcesOpen, setSourcesOpen] = useState(false);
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
                        steps={message.steps}
                        thoughtGroups={message.thoughtGroups}
                        thinking={message.thinking}
                        streaming={message.streaming}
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
                    ) : (
                        <MarkdownBody
                            content={String(message.content || "")}
                            links={citationLinks}
                            streaming={streaming}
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
                        <button
                            type="button"
                            className={cx(styles, "sources-toggle")}
                            onClick={() => setSourcesOpen((prev) => !prev)}
                            aria-expanded={sourcesOpen}
                        >
                            <Bookmark size={12} strokeWidth={1.8}/>
                            <span className={cx(styles, "sources-toggle__title")}>参考来源</span>
                            <span className={cx(styles, "sources-toggle__meta")}>{sources.length} 条</span>
                            <ChevronDown
                                size={13}
                                className={cx(styles, "sources-toggle__chevron", sourcesOpen && "is-open")}
                            />
                        </button>
                        {sourcesOpen && (
                            <div className={cx(styles, "sources-strip__body")}>
                                <ul className={cx(styles, "sources-strip__list")}>
                                    {sources.map((source, index) => {
                                        const display =
                                            source.ref !== undefined && displayMap.has(source.ref)
                                                ? displayMap.get(source.ref)!
                                                : index + 1;
                                        return (
                                            <SourceItem
                                                key={`${source.ref ?? "x"}-${source.source}-${source.location ?? ""}-${source.url ?? ""}-${source.page ?? ""}-${index}`}
                                                source={source}
                                                index={display}
                                            />
                                        );
                                    })}
                                </ul>
                            </div>
                        )}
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
