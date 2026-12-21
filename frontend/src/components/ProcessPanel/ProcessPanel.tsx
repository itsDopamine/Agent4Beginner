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
import {SourceItem} from "@/components/SourceItem";
import {formatDuration} from "@/utils/format";
import type {ProcessSource, ProcessStep, ThoughtGroup} from "@/types/process";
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
    steps?: ProcessStep[];
    thoughtGroups?: ThoughtGroup[];
    thinking?: string;
    streaming?: boolean;
    processTitle: string;
    processRunningTitle: string;
}

/** 单个思考块：一段 reasoning 只展示一次，工具调用前或最终回答前均适用。 */
function ThoughtBlock({text}: {text: string}) {
    return (
        <div className={cx(styles, "thinking")}>
            <div className={cx(styles, "thinking__title")}>
                <Brain size={13}/>
                <span>思考过程</span>
            </div>
            <p className={cx(styles, "thinking__text")}>{text}</p>
        </div>
    );
}

/** 单条工具调用步骤。 */
function StepItem({step}: {step: ProcessStep}) {
    return (
        <li className={cx(styles, "process-step", `is-${step.status}`)}>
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
                {step.note?.trim() && (
                    <p className={cx(styles, "process-step__note")}>{step.note}</p>
                )}
                {step.summary && (
                    <p className={cx(styles, "process-step__summary")}>{formatStepSummary(step)}</p>
                )}
                {step.args && Object.keys(step.args).length > 0 && (
                    <details className={cx(styles, "process-step__details")}>
                        <summary>调用参数</summary>
                        <pre className={cx(styles, "process-step__code")}>
                            {JSON.stringify(step.args, null, 2)}
                        </pre>
                    </details>
                )}
                {step.result && (
                    <details className={cx(styles, "process-step__details")}>
                        <summary>工具返回原文</summary>
                        <pre className={cx(styles, "process-step__code")}>{step.result}</pre>
                    </details>
                )}
                {step.sources && step.sources.length > 0 && (
                    <ul className={cx(styles, "process-sources")}>
                        {step.sources.map((source: ProcessSource, index: number) => (
                            <SourceItem
                                key={`${source.ref ?? "x"}-${source.source}-${source.location ?? ""}-${source.url ?? ""}-${source.page ?? ""}-${index}`}
                                source={source}
                            />
                        ))}
                    </ul>
                )}
            </div>
        </li>
    );
}

/**
 * 把步骤按思考批次组装成有序片段。
 * 一段思考与它触发的一批工具来自同一次模型输出：思考只展示一次，作为该批工具的前置
 * 事件；没有归属批次的步骤（模型未输出思考直接调用）原样平铺。片段顺序遵循 steps
 * 首次出现顺序，保证真实时序。
 */
interface Segment {
    key: string;
    group?: ThoughtGroup;
    steps: ProcessStep[];
}

function buildSegments(steps: ProcessStep[], groups: ThoughtGroup[]): Segment[] {
    const byBatch = new Map<string, ProcessStep[]>();
    for (const step of steps) {
        if (!step.batchId) continue;
        const bucket = byBatch.get(step.batchId) ?? [];
        bucket.push(step);
        byBatch.set(step.batchId, bucket);
    }
    const groupById = new Map(groups.map((group) => [group.id, group]));

    const segments: Segment[] = [];
    // 按 steps 中批次首次出现顺序排列，缺失批次映射的组也补上（如流式早期只有组）。
    const seen = new Set<string>();
    for (const step of steps) {
        const id = step.batchId;
        if (!id || seen.has(id)) continue;
        seen.add(id);
        segments.push({
            key: `group-${id}`,
            group: groupById.get(id),
            steps: byBatch.get(id) ?? [],
        });
    }
    for (const group of groups) {
        if (seen.has(group.id)) continue;
        seen.add(group.id);
        segments.push({key: `group-${group.id}`, group, steps: byBatch.get(group.id) ?? []});
    }
    // 无批次归属的步骤：按原 order 逐个平铺，保持时序。
    for (const step of steps) {
        if (step.batchId && groupById.has(step.batchId)) continue;
        segments.push({key: `step-${step.id}`, steps: [step]});
    }
    return segments;
}

export function ProcessPanel({
    steps = [],
    thoughtGroups = [],
    thinking = "",
    streaming = false,
    processTitle,
    processRunningTitle,
}: ProcessPanelProps) {
    // null = 跟随生成状态：生成中展开、结束自动折叠；用户手动点过则固定其选择。
    const [manualOpen, setManualOpen] = useState<boolean | null>(null);
    const groups = thoughtGroups;
    const hasSteps = steps.length > 0;
    const hasThinking = thinking.trim().length > 0;
    const hasGroups = groups.some((group) => group.text.trim().length > 0);

    const running = streaming || steps.some((step) => step.status === "running");
    const open = manualOpen ?? running;
    const toggleOpen = () => setManualOpen(!open);

    if (!hasSteps && !hasThinking && !hasGroups) return null;
    const summaryParts: string[] = [];
    if (hasSteps) summaryParts.push(`${steps.length} 步`);
    if (hasThinking || hasGroups) summaryParts.push("含思考");

    return (
        <div className={cx(styles, "process")}>
            <button
                type="button"
                className={cx(styles, "process__toggle")}
                onClick={toggleOpen}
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
                    {/* 按真实时序渲染：一段思考只展示一次，其后是它触发的一批工具；
                        多工具时明确标注它们是同一次输出触发的，不伪装成某一步的思考。 */}
                    {buildSegments(steps, groups).map((segment) => (
                        <div key={segment.key} className={cx(styles, "process__segment")}>
                            {segment.group?.text.trim() && (
                                <ThoughtBlock text={segment.group.text}/>
                            )}
                            {segment.group && segment.steps.length > 1 && (
                                <p className={cx(styles, "process__batch-hint")}>
                                    这段思考之后，模型在同一次输出中调用了 {segment.steps.length} 个工具
                                </p>
                            )}
                            {segment.steps.length > 0 && (
                                <ol className={cx(styles, "process__steps")}>
                                    {segment.steps.map((step) => (
                                        <StepItem key={step.id} step={step}/>
                                    ))}
                                </ol>
                            )}
                        </div>
                    ))}
                    {hasThinking && <ThoughtBlock text={thinking}/>}
                </div>
            )}
        </div>
    );
}
