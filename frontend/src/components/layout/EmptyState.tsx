"use client";

/**
 * 空状态：用印章式图标 + 编辑式排版说明如何开始一次对话。
 */
import {Camera, Compass, Sparkles} from "lucide-react";
import type {AgentConfig} from "@/types/chat";
import styles from "./EmptyState.module.css";
import {cx} from "@/utils/classes";

interface EmptyStateProps {
    config: AgentConfig;
}

export function EmptyState({config}: EmptyStateProps) {
    return (
        <section className={cx(styles, "empty-state")}>
            <div className={cx(styles, "empty-state__seal")} aria-hidden="true">
                {config.emptyIcon === "camera" ? (
                    <Camera size={26} strokeWidth={1.6}/>
                ) : config.emptyIcon === "compass" ? (
                    <Compass size={26} strokeWidth={1.6}/>
                ) : (
                    <Sparkles size={26} strokeWidth={1.6}/>
                )}
            </div>
            <p className={cx(styles, "empty-state__eyebrow")}>{config.emptyNote}</p>
            <h2 className={cx(styles, "empty-state__title")}>{config.emptyTitle}</h2>
            <p className={cx(styles, "empty-state__copy")}>{config.emptyCopy}</p>
            <ol className={cx(styles, "empty-state__steps")}>
                {config.steps.map((step, index) => (
                    <li key={step} className={cx(styles, "empty-step")}>
                        <span className={cx(styles, "empty-step__num")}>
                            {String(index + 1).padStart(2, "0")}
                        </span>
                        <span>{step}</span>
                    </li>
                ))}
            </ol>
        </section>
    );
}
