"use client";

/**
 * 单条来源：展示名称/位置/页码；有摘要时折叠在 details 中，有链接时可新窗口打开。
 * strip 变体（助手回答下方常驻卡片）额外显示序号徽标。
 */
import {ChevronDown, ExternalLink} from "lucide-react";
import type {ProcessSource} from "@/types/chat";
import styles from "./SourceItem.module.css";
import {cx} from "@/utils/classes";

interface SourceItemProps {
    source: ProcessSource;
    index?: number;
    // 来源卡片的锚点 id（含消息 id，跨消息唯一）；正文引用徽标据此跳转。
    anchorId?: string;
}

/**
 * 搜索摘要常混入网页里的 Markdown 图片/链接语法与裸 URL，且经常被截断成畸形碎片
 * （如 `!(!一天零一页![`、`![(w=750&h=500)`）。这里做宽容的纯文本化兜底：
 * 先剥离成对的图片/链接语法，再清除孤立的语法标记与 URL，最后只保留可读文字。
 * 后端在入库时已清洗一次，这里再兜底一层，保证不同来源端点的数据都能正常展示。
 */
function cleanSnippet(raw: string): string {
    let text = raw;
    // 标准图片 ![alt](url)：整体删除
    text = text.replace(/!\[[^\]]*\]\([^)]*\)/g, " ");
    // 标准链接 [text](url)：保留文字
    text = text.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");
    // 畸形图片：![ 后紧跟 ( 参数 或 alt+URL 但被截断（缺右括号）
    text = text.replace(/!\[[^\]]*\([^)\s]*/g, " ");
    // 反复剥离孤立碎片（只删标记本身，不吞后面的正文）
    let previous: string;
    do {
        previous = text;
        text = text
            .replace(/\]\([^)\s]*/g, " ")
            .replace(/!\[/g, " ");
    } while (text !== previous);
    // 裸 URL 删除
    text = text.replace(/https?:\/\/[^\s<>"'，。；）】]+/g, " ");
    // 清除残余语法符号与不可见控制字符，压缩空白
    text = text.replace(/[\[\]!()<>]/g, " ").replace(/[\u0000-\u001f\u007f]/g, " ");
    return text.replace(/\s+/g, " ").trim();
}

/** URL 只取域名，避免长链接撑破卡片；非 URL 返回 null。 */
function hostOf(value: string): string | null {
    if (!/^https?:\/\//.test(value)) return null;
    try {
        return new URL(value).hostname.replace(/^www\./, "");
    } catch {
        return null;
    }
}

export function SourceItem({source, index, anchorId}: SourceItemProps) {
    const host = hostOf(source.source);
    const name = host ?? source.source;
    // 有原文链接就不需要再显示网站地址；无链接时（如本地资料库）保留位置信息
    const showLocation = Boolean(source.location) && !source.url;
    const snippet = source.snippet ? cleanSnippet(source.snippet) : "";
    // 清洗后几乎没有正文（如只剩图片语法）就不展开，避免空摘要卡片
    const expandable = snippet.length >= 4;

    const badge = typeof index === "number" ? (
        <span className={cx(styles, "source-item__index")} aria-hidden="true">{index}</span>
    ) : null;

    const link = source.url ? (
        <a
            className={cx(styles, "source-item__link")}
            href={source.url}
            target="_blank"
            rel="noopener noreferrer"
            title="打开来源网页"
            onClick={(event) => event.stopPropagation()}
        >
            <ExternalLink size={11} strokeWidth={1.8}/>
            <span>原文</span>
        </a>
    ) : null;

    const head = (
        <>
            {badge}
            <span className={cx(styles, "source-item__name")} title={source.source}>
                {name}
            </span>
            {showLocation && (
                <span className={cx(styles, "source-item__location")} title={source.location}>
                    {hostOf(source.location!) ?? source.location}
                </span>
            )}
            {typeof source.page === "number" && source.page > 0 && (
                <span className={cx(styles, "source-item__page")}>第 {source.page} 页</span>
            )}
            {link}
        </>
    );

    if (expandable) {
        return (
            <li
                id={anchorId}
                className={cx(styles, "source-item", "source-item--expandable", index !== undefined && "source-item--card")}
            >
                <details className={cx(styles, "source-item__details")}>
                    <summary className={cx(styles, "source-item__summary")}>
                        {head}
                        <ChevronDown
                            size={12}
                            strokeWidth={1.8}
                            className={cx(styles, "source-item__chevron")}
                            aria-hidden="true"
                        />
                    </summary>
                    <div className={cx(styles, "source-item__body")}>
                        <p className={cx(styles, "source-item__snippet")}>{snippet}</p>
                    </div>
                </details>
            </li>
        );
    }

    return (
        <li
            id={typeof index === "number" ? `source-${index}` : undefined}
            className={cx(styles, "source-item", index !== undefined && "source-item--card")}
        >
            {head}
        </li>
    );
}
