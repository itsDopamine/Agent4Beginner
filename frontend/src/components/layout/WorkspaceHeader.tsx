"use client";

/**
 * 工作区顶栏：当前会话标题、移动端菜单与新建会话入口。
 */
import {Menu, Plus} from "lucide-react";
import type {AgentConfig} from "@/types/chat";

interface WorkspaceHeaderProps {
    config: AgentConfig;
    title: string;
    processing: boolean;
    onOpenSidebar: () => void;
    onNewChat: () => void;
}

export function WorkspaceHeader({
    config,
    title,
    processing,
    onOpenSidebar,
    onNewChat,
}: WorkspaceHeaderProps) {
    return (
        <header className="workspace-header">
            <button
                type="button"
                className="icon-button workspace-header__menu"
                onClick={onOpenSidebar}
                aria-label="打开历史会话"
            >
                <Menu size={18}/>
            </button>
            <div className="workspace-header__heading">
                <p className="workspace-header__eyebrow">{config.eyebrow}</p>
                <h1 className="workspace-header__title">{title}</h1>
            </div>
            <button
                type="button"
                className="icon-button workspace-header__new"
                onClick={onNewChat}
                disabled={processing}
                aria-label={config.newChatLabel}
                title={config.newChatLabel}
            >
                <Plus size={18}/>
            </button>
        </header>
    );
}
