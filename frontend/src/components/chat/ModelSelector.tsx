"use client";

/**
 * 模型选择器：展示可用模型、额度进度与手动刷新。
 */
import {useCallback, useEffect, useRef, useState} from "react";
import {Check, ChevronDown, RefreshCw} from "lucide-react";
import {getModels} from "@/services/models";
import {formatQuota, quotaWidth} from "@/utils/format";
import type {AgentKey, ModelOption} from "@/types/chat";
import styles from "./ModelSelector.module.css";
import {cx} from "@/utils/classes";

interface ModelSelectorProps {
    value: string;
    onChange: (model: string) => void;
    disabled?: boolean;
    agent?: AgentKey;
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

    const loadModels = useCallback(async (refresh = false) => {
        setLoading(true);
        setError("");
        try {
            const data = await getModels(agent, refresh);
            setModels(data);
            if (!value && data.length > 0) {
                onChange(data[0].model);
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : "加载模型失败");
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
        if (next) void loadModels(false);
    };

    return (
        <div className={cx(styles, "model-selector")} ref={wrapperRef}>
            <button
                type="button"
                className={cx(styles, "model-trigger")}
                onClick={toggle}
                disabled={disabled}
                aria-expanded={open}
                aria-haspopup="listbox"
                title="选择对话模型"
            >
                <span className={cx(styles, "model-trigger__dot")} aria-hidden="true"/>
                <span className={cx(styles, "model-trigger__name")}>
                    {value || (loading ? "加载中…" : "选择模型")}
                </span>
                <span className={cx(styles, "model-trigger__quota")}>
                    {current ? formatQuota(current.remaining_percent) : ""}
                </span>
                <ChevronDown
                    size={13}
                    className={cx(styles, "model-trigger__chevron", open && "is-open")}
                />
            </button>

            {open && (
                <div className={cx(styles, "model-menu")} role="listbox">
                    <div className={cx(styles, "model-menu__head")}>
                        <span>可用模型</span>
                        <button
                            type="button"
                            className={cx(styles, "model-menu__refresh")}
                            onClick={() => void loadModels(true)}
                            disabled={loading}
                            aria-label="刷新模型额度"
                        >
                            <RefreshCw size={13} className={loading ? "animate-spin" : ""}/>
                        </button>
                    </div>

                    {error && <p className={cx(styles, "model-menu__error")}>{error}</p>}
                    {models.length === 0 && !loading && !error && (
                        <p className={cx(styles, "model-menu__empty")}>暂无可用模型</p>
                    )}

                    {models.map((model) => {
                        const selected = model.model === value;
                        return (
                            <button
                                key={model.model}
                                type="button"
                                role="option"
                                aria-selected={selected}
                                className={cx(styles, "model-option", selected && "is-selected")}
                                onClick={() => {
                                    if (model.remaining <= 0 || model.remaining_percent === null) {
                                        showToast("该模型暂无可用额度，调用可能失败");
                                    }
                                    onChange(model.model);
                                    setOpen(false);
                                }}
                            >
                                <span className={cx(styles, "model-option__top")}>
                                    <span className={cx(styles, "model-option__name")}>{model.model}</span>
                                    {selected && <Check size={14}/>}
                                </span>
                                <span className={cx(styles, "model-option__meta")}>
                                    <span
                                        className={cx(
                                            styles,
                                            "model-type",
                                            model.type === "Multimodal" && "is-multimodal"
                                        )}
                                    >
                                        {model.type === "Multimodal" ? "多模态" : "文本"}
                                    </span>
                                    <span className={cx(styles, "model-bar")} aria-hidden="true">
                                        <span style={{width: `${quotaWidth(model.remaining_percent)}%`}}/>
                                    </span>
                                    <span className={cx(styles, "model-percent")}>
                                        {formatQuota(model.remaining_percent)}
                                    </span>
                                </span>
                            </button>
                        );
                    })}
                </div>
            )}

            {toast && (
                <div className={cx(styles, "model-toast")} role="status">
                    {toast}
                </div>
            )}
        </div>
    );
}
