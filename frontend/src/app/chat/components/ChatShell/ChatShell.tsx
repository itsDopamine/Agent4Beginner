"use client";

/**
 * 聊天页外壳：整体布局容器 + 历史侧栏 + 遮罩。
 * 工作区主体作为 children 由 ChatWorkspace 填充。侧栏开关来自聊天域，账号弹窗由 AuthProvider 跨路由渲染。
 */
import type {ReactNode} from "react";
import {AppSidebar} from "@/app/chat/components/AppSidebar";
import {useChatApp} from "@/app/chat/ChatProvider";
import {useAuth} from "@/app/components/AuthProvider";
import styles from "./ChatShell.module.css";
import {cx} from "@/utils/classes";

export function ChatShell({children}: {children: ReactNode}) {
    const {
        sessions,
        sessionQuery,
        threadId,
        processing,
        sidebarOpen,
        openSidebar,
        closeSidebar,
        setSessionQuery,
        handleNewChat,
        handleSelectSession,
        handleDeleteSession,
        handleRenameSession,
    } = useChatApp();
    const {
        account,
        authReady,
        authBusy,
        openAuth,
        handleLogout,
    } = useAuth();

    const handleSelectSessionClick = (targetThreadId: string) => {
        handleSelectSession(targetThreadId);
        closeSidebar();
    };
    const handleNewChatClick = () => {
        handleNewChat();
        closeSidebar();
    };
    const confirmDeleteSession = (targetThreadId: string) => {
        if (!window.confirm("删除这条历史会话？删除后聊天记录将无法恢复。")) return;
        void handleDeleteSession(targetThreadId);
    };

    return (
        <div className={`${cx(styles, "app-shell")} theme-app`}>
            <AppSidebar
                sessions={sessions}
                sessionQuery={sessionQuery}
                activeThreadId={threadId}
                processing={processing}
                open={sidebarOpen}
                account={account}
                authReady={authReady}
                authBusy={authBusy}
                onSelectSession={handleSelectSessionClick}
                onNewChat={handleNewChatClick}
                onDeleteSession={confirmDeleteSession}
                onRenameSession={handleRenameSession}
                onSessionQueryChange={setSessionQuery}
                onOpenAuth={(mode) => {
                    closeSidebar();
                    openAuth(mode);
                }}
                onLogout={handleLogout}
                onClose={closeSidebar}
            />

            {sidebarOpen && (
                <div
                    className={cx(styles, "sidebar-scrim")}
                    onClick={closeSidebar}
                    aria-hidden="true"
                />
            )}

            {children}
        </div>
    );
}
