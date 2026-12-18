"use client";

/**
 * 空状态：用印章式图标 + 编辑式排版说明如何开始一次对话。
 */
import {Camera, Compass} from "lucide-react";
import type {AgentConfig} from "@/types/chat";

interface EmptyStateProps {
    config: AgentConfig;
}

export function EmptyState({config}: EmptyStateProps) {
    return (
        <section className="empty-state">
            <div className="empty-state__seal" aria-hidden="true">
                {config.emptyIcon === "camera" ? (
                    <Camera size={26} strokeWidth={1.6}/>
                ) : (
                    <Compass size={26} strokeWidth={1.6}/>
                )}
            </div>
            <p className="empty-state__eyebrow">{config.emptyNote}</p>
            <h2 className="empty-state__title">{config.emptyTitle}</h2>
            <p className="empty-state__copy">{config.emptyCopy}</p>
            <ol className="empty-state__steps">
                {config.steps.map((step, index) => (
                    <li key={step} className="empty-step">
                        <span className="empty-step__num">
                            {String(index + 1).padStart(2, "0")}
                        </span>
                        <span>{step}</span>
                    </li>
                ))}
            </ol>
        </section>
    );
}
