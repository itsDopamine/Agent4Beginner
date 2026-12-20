"use client";

/**
 * 工作区顶栏：当前会话标题、移动端菜单与新建会话入口。
 * 单应用架构下顶栏只呈现会话本身，模式切换已移到输入区。
 */
import {Menu, Plus} from "lucide-react";
import {IconButton} from "@/components/ui/IconButton";
import styles from "./WorkspaceHeader.module.css";
import {cx} from "@/utils/classes";

interface WorkspaceHeaderProps {
    title: string;
    processing: boolean;
    onOpenSidebar: () => void;
    onNewChat: () => void;
}

export function WorkspaceHeader({
    title,
    processing,
    onOpenSidebar,
    onNewChat,
}: WorkspaceHeaderProps) {
    return (
        <header className={cx(styles, "workspace-header")}>
            <IconButton
                className={cx(styles, "workspace-header__menu")}
                onClick={onOpenSidebar}
                aria-label="打开历史会话"
            >
                <Menu size={18}/>
            </IconButton>
            <div className={cx(styles, "workspace-header__heading")}>
                <p className={cx(styles, "workspace-header__eyebrow")}>对话</p>
                <h1 className={cx(styles, "workspace-header__title")}>{title}</h1>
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
