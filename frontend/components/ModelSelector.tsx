"use client";

import {useCallback, useEffect, useRef, useState} from "react";
import {Check, ChevronDown, RefreshCw} from "lucide-react";
import {getModels} from "@/lib/api";
import type {AgentKey, ModelOption} from "@/types/chat";

interface ModelSelectorProps {
    value: string;
    onChange: (model: string) => void;
    disabled?: boolean;
    agent?: AgentKey;
}

function formatQuota(percent: number | null): string {
    if (percent === null || Number.isNaN(percent)) return "—";
    return `${Math.round(percent)}%`;
}

function quotaWidth(percent: number | null): number {
    if (percent === null || Number.isNaN(percent)) return 0;
    return Math.max(0, Math.min(100, percent));
}

export function ModelSelector({value, onChange, disabled, agent = "chef"}: ModelSelectorProps) {
    const [models, setModels] = useState<ModelOption[]>([]);
    const [open, setOpen] = useState(false);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [toast, setToast] = useState("");
    const wrapperRef = useRef<HTMLDivElement>(null);
    const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

    const showToast = (message: string) => {
        setToast(message);
        if (toastTimer.current) clearTimeout(toastTimer.current);
        toastTimer.current = setTimeout(() => setToast(""), 3200);
    };

    const loadModels = useCallback(async () => {
        setLoading(true);
        setError("");
        try {
            const data = await getModels(agent);
            setModels(data);
            if (!value && data.length > 0) {
                onChange(data[0].model);
            }
        } catch (e) {
            setError(e instanceof Error ? e.message : "加载模型失败");
        } finally {
            setLoading(false);
        }
    }, [value, onChange, agent]);

    useEffect(() => {
        void loadModels();
        // 仅在挂载时拉取；后续由展开菜单或手动刷新触发
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    useEffect(() => {
        const handlePointerDown = (event: MouseEvent) => {
            if (wrapperRef.current && !wrapperRef.current.contains(event.target as Node)) {
                setOpen(false);
            }
        };
        const handleKeyDown = (event: KeyboardEvent) => {
            if (event.key === "Escape") setOpen(false);
        };
        document.addEventListener("mousedown", handlePointerDown);
        document.addEventListener("keydown", handleKeyDown);
        return () => {
            document.removeEventListener("mousedown", handlePointerDown);
            document.removeEventListener("keydown", handleKeyDown);
            if (toastTimer.current) clearTimeout(toastTimer.current);
        };
    }, []);

    const current = models.find((model) => model.model === value);

    const toggle = () => {
        if (disabled) return;
        const next = !open;
        setOpen(next);
        if (next) void loadModels();
    };

    return (
        <div className="model-selector" ref={wrapperRef}>
            <button
                type="button"
                className="model-trigger"
                onClick={toggle}
                disabled={disabled}
                aria-expanded={open}
                aria-haspopup="listbox"
                title="选择对话模型"
            >
                <span className="model-indicator" aria-hidden="true"/>
                <span className="model-trigger-name">
                    {value || (loading ? "加载中…" : "选择模型")}
                </span>
                <span className="model-trigger-quota">
                    {current ? formatQuota(current.remaining_percent) : ""}
                </span>
                <ChevronDown size={13} className={open ? "is-open" : ""}/>
            </button>

            {open && (
                <div className="model-menu" role="listbox">
                    <div className="model-menu-head">
                        <span>可用模型</span>
                        <button
                            type="button"
                            onClick={() => void loadModels()}
                            disabled={loading}
                            aria-label="刷新模型额度"
                        >
                            <RefreshCw size={13} className={loading ? "animate-spin" : ""}/>
                        </button>
                    </div>

                    {error && <p className="model-error">{error}</p>}
                    {models.length === 0 && !loading && !error && (
                        <p className="model-empty">暂无可用模型</p>
                    )}

                    {models.map((model) => {
                        const selected = model.model === value;
                        return (
                            <button
                                key={model.model}
                                type="button"
                                role="option"
                                aria-selected={selected}
                                className={`model-option ${selected ? "is-selected" : ""}`}
                                onClick={() => {
                                    if (model.remaining <= 0 || model.remaining_percent === null) {
                                        showToast("该模型暂无可用额度，调用可能失败");
                                    }
                                    onChange(model.model);
                                    setOpen(false);
                                }}
                            >
                                <span className="model-option-top">
                                    <span className="model-option-name">{model.model}</span>
                                    {selected && <Check size={14}/>}
                                </span>
                                <span className="model-option-meta">
                                    <span className={`model-type ${model.type === "Multimodal" ? "is-multimodal" : ""}`}>
                                        {model.type === "Multimodal" ? "多模态" : "文本"}
                                    </span>
                                    <span className="model-bar" aria-hidden="true">
                                        <span style={{width: `${quotaWidth(model.remaining_percent)}%`}}/>
                                    </span>
                                    <span className="model-percent">
                                        {formatQuota(model.remaining_percent)}
                                    </span>
                                </span>
                            </button>
                        );
                    })}
                </div>
            )}

            {toast && <div className="model-toast" role="status">{toast}</div>}
        </div>
    );
}
