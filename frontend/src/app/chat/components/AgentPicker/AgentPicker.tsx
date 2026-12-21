"use client";

/**
 * 模式选择器：放在输入区，切换「当前输入模式」。
 * 单 thread 架构下切换模式不清空历史、不新建会话，只影响下一条消息用哪个 Agent。
 * 模式项从 AGENT_ORDER 动态渲染，新增模式无需改 UI 布局。
 */
import {useEffect, useRef, useState} from "react";
import {Check, ChefHat, ChevronDown, Compass, Sparkles} from "lucide-react";
import {AGENTS, AGENT_ORDER} from "@/config/agents";
import type {AgentConfig, AgentKey} from "@/types/chat";
import styles from "./AgentPicker.module.css";
import {cx} from "@/utils/classes";

interface AgentPickerProps {
    value: AgentKey;
    onChange: (agent: AgentKey) => void;
    disabled?: boolean;
}

export function AgentGlyph({icon, size = 14}: {icon: AgentConfig["icon"]; size?: number}) {
    if (icon === "chef-hat") return <ChefHat size={size} strokeWidth={1.8}/>;
    if (icon === "compass") return <Compass size={size} strokeWidth={1.8}/>;
    return <Sparkles size={size} strokeWidth={1.8}/>;
}

export function AgentPicker({value, onChange, disabled}: AgentPickerProps) {
    const [open, setOpen] = useState(false);
    const wrapperRef = useRef<HTMLDivElement>(null);
    const current = AGENTS[value];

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
        };
    }, []);

    return (
        <div className={cx(styles, "agent-picker")} ref={wrapperRef}>
            <button
                type="button"
                className={cx(styles, "agent-trigger")}
                onClick={() => setOpen((prev) => !prev)}
                disabled={disabled}
                aria-expanded={open}
                aria-haspopup="listbox"
                title="切换对话模式"
            >
                <AgentGlyph icon={current.icon} size={14}/>
                <span className={cx(styles, "agent-trigger__name")}>{current.shortName}</span>
                <ChevronDown
                    size={12}
                    className={cx(styles, "agent-trigger__chevron", open && "is-open")}
                />
            </button>

            {open && (
                <div className={cx(styles, "agent-menu")} role="listbox">
                    <p className={cx(styles, "agent-menu__head")}>选择模式</p>
                    {AGENT_ORDER.map((key) => {
                        const item = AGENTS[key];
                        const selected = key === value;
                        return (
                            <button
                                key={key}
                                type="button"
                                role="option"
                                aria-selected={selected}
                                className={cx(styles, "agent-option", selected && "is-selected")}
                                onClick={() => {
                                    onChange(key);
                                    setOpen(false);
                                }}
                            >
                                <span className={cx(styles, "agent-option__icon")}>
                                    <AgentGlyph icon={item.icon} size={15}/>
                                </span>
                                <span className={cx(styles, "agent-option__body")}>
                                    <span className={cx(styles, "agent-option__name")}>
                                        {item.name}
                                    </span>
                                    <span className={cx(styles, "agent-option__desc")}>
                                        {item.description}
                                    </span>
                                </span>
                                {selected && <Check size={14} className={cx(styles, "agent-option__check")}/>}
                            </button>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
