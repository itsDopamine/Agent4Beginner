"use client";

/**
 * 单条来源：展示名称/位置/页码；有摘要时折叠在 details 中，有链接时可新窗口打开。
 */
import {ChevronDown, ExternalLink} from "lucide-react";
import type {ProcessSource} from "@/types/chat";
import styles from "./SourceItem.module.css";
import {cx} from "@/utils/classes";

export function SourceItem({source}: {source: ProcessSource}) {
    const head = (
        <>
            <span className={cx(styles, "source-item__name")} title={source.source}>
                {source.source}
            </span>
            {source.location && (
                <span className={cx(styles, "source-item__location")}>{source.location}</span>
            )}
            {typeof source.page === "number" && source.page > 0 && (
                <span className={cx(styles, "source-item__page")}>第 {source.page} 页</span>
            )}
        </>
    );

    const link = source.url ? (
        <a
            className={cx(styles, "source-item__link")}
            href={source.url}
            target="_blank"
            rel="noopener noreferrer"
            title="打开来源网页"
        >
            <ExternalLink size={11} strokeWidth={1.8}/>
            <span>原文</span>
        </a>
    ) : null;

    if (source.snippet) {
        return (
            <li className={cx(styles, "source-item", "source-item--expandable")}>
                <details className={cx(styles, "source-item__details")}>
                    <summary className={cx(styles, "source-item__summary")}>
                        {head}
                        <span className={cx(styles, "source-item__expand-hint")}>摘要</span>
                        <ChevronDown
                            size={12}
                            strokeWidth={1.8}
                            className={cx(styles, "source-item__chevron")}
                            aria-hidden="true"
                        />
                    </summary>
                    <div className={cx(styles, "source-item__body")}>
                        <p className={cx(styles, "source-item__snippet")}>{source.snippet}</p>
                        {link}
                    </div>
                </details>
            </li>
        );
    }

    return (
        <li className={cx(styles, "source-item")}>
            {head}
            {link}
        </li>
    );
}
