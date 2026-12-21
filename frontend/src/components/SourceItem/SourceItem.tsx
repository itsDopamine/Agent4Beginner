"use client";

/**
 * 单条来源：展示名称/位置/页码；有摘要时折叠在 details 中，有链接时可新窗口打开。
 * strip 变体（助手回答下方常驻卡片）额外显示序号徽标。
 */
import {ChevronDown, ExternalLink} from "lucide-react";
import type {ProcessSource} from "@/types/process";
import {cleanSnippet} from "@/utils/cleanSnippet";
import styles from "./SourceItem.module.css";
import {cx} from "@/utils/classes";

interface SourceItemProps {
    source: ProcessSource;
    index?: number;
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

export function SourceItem({source, index}: SourceItemProps) {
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
            className={cx(styles, "source-item", index !== undefined && "source-item--card")}
        >
            {head}
        </li>
    );
}
