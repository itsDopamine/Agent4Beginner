"use client";

/**
 * 过程面板（通用组件）：展示工具调用流程与模型思考过程。
 * 标题文案由所属模式经 props 注入，本组件不写死任何模式名。
 */
import {useState} from "react";
import {
    Brain,
    ChevronDown,
    CircleAlert,
    CircleMinus,
    Database,
    Globe,
    Loader2,
    Search,
    Sparkles,
} from "lucide-react";
import {SourceList} from "@/components/chat/SourceList";
import {formatDuration} from "@/utils/format";
import type {Message, ProcessStep} from "@/types/chat";
import styles from "./ProcessPanel.module.css";
import {cx} from "@/utils/classes";

// 工具名 -> 展示名：工具是通用能力，新增工具在本表登记，与模式无关。
const TOOL_LABELS: Record<string, string> = {
    retrieve_lore: "检索资料库",
    web_search: "网络搜索",
};

function StepIcon({step}: {step: ProcessStep}) {
    if (step.status === "running") return <Loader2 size={13} className={cx(styles, "animate-spin")}/>;
    if (step.status === "error") return <CircleAlert size={13}/>;
    if (step.status === "cancelled") return <CircleMinus size={13}/>;
    if (step.name === "retrieve_lore") return <Database size={13}/>;
    if (step.name === "web_search") return <Globe size={13}/>;
    return <Search size={13}/>;
}

/** 结果只展示前若干条时补一句说明，避免误以为结果只有这些。优先用结构化计数，兼容旧文案。 */
function formatStepSummary(step: ProcessStep): string {
    const summary = step.summary ?? "";
    const shown = step.shown ?? step.sources?.length ?? 0;
    if (step.name !== "web_search" || shown <= 0) return summary;
    const total = step.total;
    if (typeof total === "number" && total > shown) {
        return `${summary}（展示前 ${shown} 条）`;
    }
    // 兼容旧后端：从文案里解析总数
    const match = summary.match(/返回\s*(\d+)\s*条结果/);
    if (match && Number(match[1]) > shown) {
        return `${summary}（展示前 ${shown} 条）`;
    }
    return summary;
}

interface ProcessPanelProps {
    message: Message;
    processTitle: string;
    processRunningTitle: string;
}

export function ProcessPanel({message, processTitle, processRunningTitle}: ProcessPanelProps) {
    const [open, setOpen] = useState(Boolean(message.streaming));
    const steps = message.steps ?? [];
    const thinking = message.thinking ?? "";
    const hasSteps = steps.length > 0;
    const hasThinking = thinking.trim().length > 0;

    if (!hasSteps && !hasThinking) return null;

    const running = Boolean(message.streaming) || steps.some((step) => step.status === "running");
    const summaryParts: string[] = [];
    if (hasSteps) summaryParts.push(`${steps.length} 步`);
    if (hasThinking) summaryParts.push("含思考");

    return (
        <div className={cx(styles, "process")}>
            <button
                type="button"
                className={cx(styles, "process__toggle")}
                onClick={() => setOpen((prev) => !prev)}
                aria-expanded={open}
            >
                {running ? (
                    <Loader2 size={14} className={cx(styles, "animate-spin")}/>
                ) : (
                    <Sparkles size={14}/>
                )}
                <span className={cx(styles, "process__title")}>
                    {running ? processRunningTitle : processTitle}
                </span>
                <span className={cx(styles, "process__meta")}>{summaryParts.join(" · ")}</span>
                <ChevronDown
                    size={14}
                    className={cx(styles, "process__chevron", open && "is-open")}
                />
            </button>
            {open && (
                <div className={cx(styles, "process__body")}>
                    {hasSteps && (
                        <ol className={cx(styles, "process__steps")}>
                            {steps.map((step, index) => (
                                <li
                                    key={step.id || `${step.name}-${index}`}
                                    className={cx(styles, "process-step", `is-${step.status}`)}
                                >
                                    <span className={cx(styles, "process-step__icon")} aria-hidden="true">
                                        <StepIcon step={step}/>
                                    </span>
                                    <div className={cx(styles, "process-step__main")}>
                                        <div className={cx(styles, "process-step__head")}>
                                            <span className={cx(styles, "process-step__name")}>
                                                {TOOL_LABELS[step.name] ?? step.name}
                                            </span>
                                            {step.query && (
                                                <span className={cx(styles, "process-step__query")}>
                                                    「{step.query}」
                                                </span>
                                            )}
                                            {step.status === "running" ? (
                                                <span className={cx(styles, "process-step__duration")}>进行中</span>
                                            ) : step.status === "cancelled" ? (
                                                <span className={cx(styles, "process-step__duration")}>已取消</span>
                                            ) : (
                                                typeof step.durationMs === "number" &&
                                                step.durationMs > 0 && (
                                                    <span className={cx(styles, "process-step__duration")}>
                                                        {formatDuration(step.durationMs)}
                                                    </span>
                                                )
                                            )}
                                        </div>
                                        {step.summary && (
                                            <p className={cx(styles, "process-step__summary")}>{formatStepSummary(step)}</p>
                                        )}
                                        {step.sources && step.sources.length > 0 && (
                                            <SourceList sources={step.sources}/>
                                        )}
                                    </div>
                                </li>
                            ))}
                        </ol>
                    )}
                    {hasThinking && (
                        <div className={cx(styles, "thinking")}>
                            <div className={cx(styles, "thinking__title")}>
                                <Brain size={13}/>
                                <span>思考过程</span>
                            </div>
                            <p className={cx(styles, "thinking__text")}>{thinking}</p>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}
