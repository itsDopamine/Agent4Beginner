"use client";

/**
 * 模式切换提示：当前选择的模式与会话中已生效的模式不同时显示。
 * 语义：切换本身不改变历史，只有发出下一条消息才让新模式参与；
 * 历史消息保留在同一会话，更早的对话按模式分别记忆、最近几轮共享。
 */
import {AgentGlyph} from "@/app/chat/components/AgentPicker/AgentPicker";
import type {AgentConfig} from "@/types/chat";
import styles from "./ModeSwitchNotice.module.css";
import {cx} from "@/utils/classes";

interface ModeSwitchNoticeProps {
    current: AgentConfig;
    applied: AgentConfig;
    onRevert: () => void;
}

export function ModeSwitchNotice({current, applied, onRevert}: ModeSwitchNoticeProps) {
    return (
        <div className={cx(styles, "mode-notice")} role="status">
            <span className={cx(styles, "mode-notice__icon")} aria-hidden="true">
                <AgentGlyph icon={current.icon} size={15}/>
            </span>
            <div className={cx(styles, "mode-notice__body")}>
                <p className={cx(styles, "mode-notice__title")}>
                    已切换到「{current.name}」，发出下一条消息后生效
                </p>
                <p className={cx(styles, "mode-notice__desc")}>
                    历史会留在同一会话；更早的对话按模式分别记忆，最近几轮共享。
                </p>
            </div>
            <button
                type="button"
                className={cx(styles, "mode-notice__revert")}
                onClick={onRevert}
            >
                切回{applied.shortName}
            </button>
        </div>
    );
}
