"use client";

/**
 * 工作区顶栏：当前会话标题、模式胶囊徽章与统计、移动端菜单与新建会话入口。
 * 单应用架构下顶栏呈现会话本身，模式切换已移到输入区；徽章随当前模式变色。
 */
import {BookOpen, Menu, MessageSquare, Plus} from "lucide-react";
import {IconButton} from "@/components/IconButton/IconButton";
import {AgentGlyph} from "@/app/chat/components/AgentPicker/AgentPicker";
import {formatMessageTime} from "@/utils/format";
import styles from "./WorkspaceHeader.module.css";
import {cx} from "@/utils/classes";
import type {AgentConfig} from "@/types/chat";

interface WorkspaceHeaderProps {
    title: string;
    config: AgentConfig;
    messageCount: number;
    sourceCount: number;
    lastTimestamp?: number;
    processing: boolean;
    onOpenSidebar: () => void;
    onNewChat: () => void;
}

export function WorkspaceHeader({
    title,
    config,
    messageCount,
    sourceCount,
    lastTimestamp,
    processing,
    onOpenSidebar,
    onNewChat,
}: WorkspaceHeaderProps) {
    const subtitle = lastTimestamp
        ? `更新于 ${formatMessageTime(lastTimestamp)}`
        : "暂无消息";

    return (
        <header className={cx(styles, "workspace-header")}>
            <IconButton
                className={cx(styles, "workspace-header__menu")}
                onClick={onOpenSidebar}
                aria-label="打开历史会话"
            >
                <Menu size={18}/>
            </IconButton>
            <div className={cx(styles, "workspace-header__badge")} title={config.description}>
                <AgentGlyph icon={config.icon} size={13}/>
                <span>{config.name}</span>
                <span className={cx(styles, "workspace-header__badge-dot")} aria-hidden="true"/>
            </div>
            <div className={cx(styles, "workspace-header__heading")}>
                <h1 className={cx(styles, "workspace-header__title")}>{title}</h1>
                <p className={cx(styles, "workspace-header__subtitle")}>{subtitle}</p>
            </div>
            <div className={cx(styles, "workspace-header__meta")}>
                {sourceCount > 0 && (
                    <span className={cx(styles, "workspace-header__pill")} title="本次会话引用的来源数">
                        <BookOpen size={12} strokeWidth={1.8}/>
                        <span>{sourceCount} 条来源</span>
                    </span>
                )}
                <span className={cx(styles, "workspace-header__pill")} title="本次会话消息数">
                    <MessageSquare size={12} strokeWidth={1.8}/>
                    <span>{messageCount} 条消息</span>
                </span>
            </div>
            <IconButton
                className={cx(styles, "workspace-header__new")}
                onClick={onNewChat}
                disabled={processing}
                aria-label="新建对话"
                title="新建对话"
            >
                <Plus size={18}/>
            </IconButton>
        </header>
    );
}
