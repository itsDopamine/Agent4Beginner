"use client";

/**
 * 考据过程面板：展示 Agent 工具调用流程与模型思考过程。
 */
import {useState} from "react";
import {
    Brain,
    ChevronDown,
    CircleAlert,
    Database,
    Globe,
    Loader2,
    Search,
    Sparkles,
} from "lucide-react";
import type {Message, ProcessStep} from "@/types/chat";

const TOOL_LABELS: Record<string, string> = {
    retrieve_lore: "检索资料库",
    web_search: "网络搜索",
};

function formatDuration(durationMs: number): string {
    if (durationMs < 1000) return `${durationMs} ms`;
    return `${(durationMs / 1000).toFixed(1)} s`;
}

function StepIcon({step}: {step: ProcessStep}) {
    if (step.status === "running") {
        return <Loader2 size={13} className="animate-spin"/>;
    }
    if (step.status === "error") {
        return <CircleAlert size={13}/>;
    }
    if (step.name === "retrieve_lore") {
        return <Database size={13}/>;
    }
    if (step.name === "web_search") {
        return <Globe size={13}/>;
    }
    return <Search size={13}/>;
}

interface ProcessPanelProps {
    message: Message;
}

export function ProcessPanel({message}: ProcessPanelProps) {
    const steps = message.steps ?? [];
    const thinking = message.thinking ?? "";
    const hasSteps = steps.length > 0;
    const hasThinking = thinking.trim().length > 0;
    const [open, setOpen] = useState(Boolean(message.streaming));

    if (!hasSteps && !hasThinking) return null;

    const running = Boolean(message.streaming) || steps.some((step) => step.status === "running");
    const summaryParts: string[] = [];
    if (hasSteps) summaryParts.push(`${steps.length} 步`);
    if (hasThinking) summaryParts.push("含思考");

    return (
        <div className="process-panel">
            <button
                type="button"
                className="process-toggle"
                onClick={() => setOpen((prev) => !prev)}
                aria-expanded={open}
            >
                {running ? (
                    <Loader2 size={14} className="animate-spin"/>
                ) : (
                    <Sparkles size={14}/>
                )}
                <span className="process-toggle-title">{running ? "正在考据…" : "考据过程"}</span>
                <span className="process-toggle-meta">{summaryParts.join(" · ")}</span>
                <ChevronDown size={14} className={open ? "is-open" : ""}/>
            </button>
            {open && (
                <div className="process-body">
                    {hasSteps && (
                        <ol className="process-steps">
                            {steps.map((step, index) => (
                                <li
                                    key={step.id || `${step.name}-${index}`}
                                    className={`process-step is-${step.status}`}
                                >
                                    <span className="process-step-icon" aria-hidden="true">
                                        <StepIcon step={step}/>
                                    </span>
                                    <div className="process-step-main">
                                        <div className="process-step-head">
                                            <span className="process-step-name">
                                                {TOOL_LABELS[step.name] ?? step.name}
                                            </span>
                                            {step.query && (
                                                <span className="process-step-query">
                                                    「{step.query}」
                                                </span>
                                            )}
                                            {step.status === "running" ? (
                                                <span className="process-step-duration">进行中</span>
                                            ) : (
                                                typeof step.durationMs === "number" &&
                                                step.durationMs > 0 && (
                                                    <span className="process-step-duration">
                                                        {formatDuration(step.durationMs)}
                                                    </span>
                                                )
                                            )}
                                        </div>
                                        {step.summary && (
                                            <p className="process-step-summary">{step.summary}</p>
                                        )}
                                        {step.sources && step.sources.length > 0 && (
                                            <ul className="source-list">
                                                {step.sources.map((source, sourceIndex) => (
                                                    <li
                                                        key={`${source.source}-${source.location ?? ""}-${sourceIndex}`}
                                                        className="source-item"
                                                    >
                                                        <span className="source-name">
                                                            {source.source}
                                                        </span>
                                                        {source.location && (
                                                            <span className="source-location">
                                                                {source.location}
                                                            </span>
                                                        )}
                                                    </li>
                                                ))}
                                            </ul>
                                        )}
                                    </div>
                                </li>
                            ))}
                        </ol>
                    )}
                    {hasThinking && (
                        <div className="thinking-block">
                            <div className="thinking-title">
                                <Brain size={13}/>
                                <span>思考过程</span>
                            </div>
                            <p className="thinking-text">{thinking}</p>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}
