"use client";

/**
 * 历史会话侧栏：Agent 切换、新建会话、后端搜索、重命名与按时间分组的历史列表。
 * 桌面端常驻左侧，移动端作为抽屉滑出。
 */
import {useCallback, useEffect, useMemo, useRef, useState} from "react";
import type {KeyboardEvent as ReactKeyboardEvent} from "react";
import {ChefHat, Compass, Loader2, LogOut, Pencil, Plus, Search, Trash2, UserRound, X} from "lucide-react";
import {AGENT_ORDER} from "@/config/agents";
import {IconButton} from "@/components/ui/IconButton";
import {formatSessionTime, sessionGroupOf, startOfToday} from "@/utils/format";
import type {SessionGroupKey} from "@/utils/format";
import type {AccountUser, AuthActionResult} from "@/types/auth";
import type {AgentConfig, AgentKey, ChatSession} from "@/types/chat";
import type {AuthMode} from "@/components/auth/AuthDialog";
import styles from "./AppSidebar.module.css";
import {cx} from "@/utils/classes";

const GROUP_ORDER: SessionGroupKey[] = ["today", "week", "older"];
const GROUP_LABELS: Record<SessionGroupKey, string> = {
    today: "今天",
    week: "近 7 天",
    older: "更早",
};
const SEARCH_DEBOUNCE_MS = 250;
const RENAME_MAX_LENGTH = 60;

interface AppSidebarProps {
    activeAgent: AgentKey;
    agents: Record<AgentKey, AgentConfig>;
    sessions: ChatSession[];
    sessionQuery: string;
    activeThreadId: string;
    processing: boolean;
    open: boolean;
    account: AccountUser | null;
    authReady: boolean;
    authBusy: boolean;
    onSelectAgent: (agent: AgentKey) => void;
    onSelectSession: (threadId: string) => void;
    onNewChat: () => void;
    onDeleteSession: (threadId: string) => void;
    onRenameSession: (threadId: string, title: string) => Promise<{ok: boolean; error?: string}>;
    onSessionQueryChange: (query: string) => void;
    onOpenAuth: (mode: AuthMode) => void;
    onLogout: () => Promise<AuthActionResult>;
    onClose: () => void;
}

export function AppSidebar({
    activeAgent,
    agents,
    sessions,
    sessionQuery,
    activeThreadId,
    processing,
    open,
    account,
    authReady,
    authBusy,
    onSelectAgent,
    onSelectSession,
    onNewChat,
    onDeleteSession,
    onRenameSession,
    onSessionQueryChange,
    onOpenAuth,
    onLogout,
    onClose,
}: AppSidebarProps) {
    const [query, setQuery] = useState(sessionQuery);
    const [editingId, setEditingId] = useState<string | null>(null);
    const [draftTitle, setDraftTitle] = useState("");
    const [renameError, setRenameError] = useState("");
    const [accountError, setAccountError] = useState("");
    const editingIdRef = useRef<string | null>(null);
    const editInputRef = useRef<HTMLInputElement>(null);
    const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    const config = agents[activeAgent];
    const BrandIcon = activeAgent === "chef" ? ChefHat : Compass;

    useEffect(() => {
        if (!open) return;
        const handleKeyDown = (event: KeyboardEvent) => {
            if (event.key === "Escape" && !editingIdRef.current) onClose();
        };
        window.addEventListener("keydown", handleKeyDown);
        return () => window.removeEventListener("keydown", handleKeyDown);
    }, [open, onClose]);

    useEffect(() => {
        return () => {
            if (debounceRef.current) clearTimeout(debounceRef.current);
        };
    }, []);

    useEffect(() => {
        if (!renameError) return;
        const timer = setTimeout(() => setRenameError(""), 3200);
        return () => clearTimeout(timer);
    }, [renameError]);

    useEffect(() => {
        if (!accountError) return;
        const timer = setTimeout(() => setAccountError(""), 4000);
        return () => clearTimeout(timer);
    }, [accountError]);

    useEffect(() => {
        if (!editingId) return;
        editInputRef.current?.focus();
        editInputRef.current?.select();
    }, [editingId]);

    const handleQueryChange = (value: string) => {
        setQuery(value);
        setRenameError("");
        if (debounceRef.current) clearTimeout(debounceRef.current);
        const keyword = value.trim();
        if (!keyword) {
            onSessionQueryChange("");
            return;
        }
        debounceRef.current = setTimeout(() => {
            onSessionQueryChange(keyword);
        }, SEARCH_DEBOUNCE_MS);
    };

    const today = useMemo(() => startOfToday(), []);
    const groups = useMemo(() => {
        const sorted = [...sessions].sort((a, b) => b.updatedAt - a.updatedAt);
        const buckets: Record<SessionGroupKey, ChatSession[]> = {
            today: [],
            week: [],
            older: [],
        };
        for (const session of sorted) {
            buckets[sessionGroupOf(session.updatedAt, today)].push(session);
        }
        return GROUP_ORDER.map((key) => ({
            key,
            label: GROUP_LABELS[key],
            items: buckets[key],
        })).filter((group) => group.items.length > 0);
    }, [sessions, today]);

    const startEditing = useCallback(
        (session: ChatSession) => {
            if (processing) return;
            editingIdRef.current = session.threadId;
            setEditingId(session.threadId);
            setDraftTitle(session.title);
            setRenameError("");
        },
        [processing]
    );

    const cancelEditing = useCallback(() => {
        editingIdRef.current = null;
        setEditingId(null);
        setDraftTitle("");
    }, []);

    const saveEditing = useCallback(async () => {
        const targetId = editingIdRef.current;
        if (!targetId) return;
        const target = sessions.find((session) => session.threadId === targetId);
        const nextTitle = draftTitle.trim();
        editingIdRef.current = null;
        setEditingId(null);
        setDraftTitle("");
        if (processing || !target) return;
        // 空标题不保存，保留原标题
        if (!nextTitle) return;
        if (nextTitle.length > RENAME_MAX_LENGTH) {
            setRenameError("标题不能超过 60 个字");
            return;
        }
        if (nextTitle === target.title) return;
        const result = await onRenameSession(targetId, nextTitle);
        if (!result.ok) {
            setRenameError(result.error ?? "重命名会话失败");
        }
    }, [draftTitle, onRenameSession, processing, sessions]);

    const handleLogoutClick = useCallback(async () => {
        setAccountError("");
        const result = await onLogout();
        if (!result.ok) {
            setAccountError(result.error ?? "退出登录失败，请稍后重试。");
        }
    }, [onLogout]);

    const handleEditKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
        if (event.key === "Enter") {
            event.preventDefault();
            if (processing) return;
            if (!draftTitle.trim()) return;
            void saveEditing();
        } else if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            cancelEditing();
        }
    };

    const searching = query.trim().length > 0 || sessionQuery.trim().length > 0;

    return (
        <aside className={cx(styles, "sidebar", open && "is-open")} aria-label="历史会话">
            <div className={cx(styles, "sidebar__header")}>
                <div className={cx(styles, "sidebar__brand")}>
                    <div className={cx(styles, "brand-mark")}>
                        <BrandIcon size={19} strokeWidth={1.8}/>
                    </div>
                    <div className={cx(styles, "sidebar__brand-text")}>
                        <p className={cx(styles, "sidebar__eyebrow")}>{config.eyebrow}</p>
                        <p className={cx(styles, "sidebar__name")}>{config.name}</p>
                    </div>
                </div>
                <IconButton
                    className={cx(styles, "sidebar__close")}
                    onClick={onClose}
                    aria-label="收起历史会话"
                >
                    <X size={18}/>
                </IconButton>
            </div>

            <div className={cx(styles, "sidebar__controls")}>
                <nav className={cx(styles, "agent-tabs")} aria-label="切换 Agent">
                    {AGENT_ORDER.map((key) => {
                        const item = agents[key];
                        const active = key === activeAgent;
                        const Icon = key === "chef" ? ChefHat : Compass;
                        return (
                            <button
                                key={key}
                                type="button"
                                className={cx(styles, "agent-tab", active && "is-active")}
                                onClick={() => onSelectAgent(key)}
                                aria-pressed={active}
                            >
                                <Icon size={14} strokeWidth={1.8}/>
                                <span>{item.name}</span>
                            </button>
                        );
                    })}
                </nav>

                <button
                    type="button"
                    className={cx(styles, "sidebar__new-chat")}
                    onClick={() => {
                        onNewChat();
                        onClose();
                    }}
                    disabled={processing}
                    title={processing ? "回答生成中，请稍候" : config.newChatLabel}
                >
                    <Plus size={16} strokeWidth={2.2}/>
                    <span>{config.newChatLabel}</span>
                </button>

                <label className={cx(styles, "session-search")}>
                    <Search
                        size={14}
                        strokeWidth={1.9}
                        className={cx(styles, "session-search__icon")}
                        aria-hidden="true"
                    />
                    <input
                        type="text"
                        className={cx(styles, "session-search__input")}
                        value={query}
                        onChange={(event) => handleQueryChange(event.target.value)}
                        placeholder="搜索标题或消息内容…"
                        aria-label="搜索历史会话标题或消息内容"
                    />
                </label>

                {renameError && (
                    <p className={cx(styles, "sidebar__error")} role="alert">
                        {renameError}
                    </p>
                )}
            </div>

            <div className={cx(styles, "sidebar__list")}>
                {groups.length === 0 ? (
                    <p className={cx(styles, "sidebar__empty")}>
                        {searching
                            ? "没有找到匹配的会话"
                            : "还没有历史会话\n开始聊天后会自动保留在这里"}
                    </p>
                ) : (
                    groups.map((group) => (
                        <section key={group.key} className={cx(styles, "session-group")} aria-label={group.label}>
                            <h2 className={cx(styles, "session-group__label")}>{group.label}</h2>
                            <ul className={cx(styles, "session-group__items")}>
                                {group.items.map((session) => {
                                    const active = session.threadId === activeThreadId;
                                    const editing = editingId === session.threadId;
                                    return (
                                        <li
                                            key={session.threadId}
                                            className={cx(
                                                styles,
                                                "session-item",
                                                active && "is-active",
                                                editing && "is-editing"
                                            )}
                                        >
                                            {editing ? (
                                                <div className={cx(styles, "session-item__editing")}>
                                                    <input
                                                        ref={editInputRef}
                                                        type="text"
                                                        className={cx(styles, "session-item__edit-input")}
                                                        value={draftTitle}
                                                        onChange={(event) =>
                                                            setDraftTitle(event.target.value)
                                                        }
                                                        onKeyDown={handleEditKeyDown}
                                                        onBlur={() => {
                                                            if (editingIdRef.current) {
                                                                void saveEditing();
                                                            }
                                                        }}
                                                        maxLength={RENAME_MAX_LENGTH}
                                                        disabled={processing}
                                                        aria-label="重命名会话"
                                                        placeholder="输入会话标题"
                                                    />
                                                    <span className={cx(styles, "session-item__edit-count")}>
                                                        {draftTitle.trim().length}/
                                                        {RENAME_MAX_LENGTH}
                                                    </span>
                                                </div>
                                            ) : (
                                                <>
                                                    <button
                                                        type="button"
                                                        className={cx(styles, "session-item__select")}
                                                        onClick={() => {
                                                            onSelectSession(session.threadId);
                                                            onClose();
                                                        }}
                                                        disabled={processing}
                                                        aria-current={active ? "true" : undefined}
                                                        title={session.title}
                                                    >
                                                        <span className={cx(styles, "session-item__title")}>
                                                            {session.title}
                                                        </span>
                                                        <span className={cx(styles, "session-item__meta")}>
                                                            <span className={cx(styles, "session-item__time")}>
                                                                {formatSessionTime(
                                                                    session.updatedAt,
                                                                    today
                                                                )}
                                                            </span>
                                                            {session.preview && (
                                                                <span className={cx(styles, "session-item__preview")}>
                                                                    · {session.preview}
                                                                </span>
                                                            )}
                                                        </span>
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className={cx(styles, "session-item__edit")}
                                                        onClick={() => startEditing(session)}
                                                        disabled={processing}
                                                        aria-label={`重命名会话：${session.title}`}
                                                        title="重命名会话"
                                                    >
                                                        <Pencil size={13} strokeWidth={1.8}/>
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className={cx(styles, "session-item__delete")}
                                                        onClick={() =>
                                                            onDeleteSession(session.threadId)
                                                        }
                                                        disabled={processing}
                                                        aria-label={`删除会话：${session.title}`}
                                                        title="删除会话"
                                                    >
                                                        <Trash2 size={14} strokeWidth={1.8}/>
                                                    </button>
                                                </>
                                            )}
                                        </li>
                                    );
                                })}
                            </ul>
                        </section>
                    ))
                )}
            </div>

            <div className={cx(styles, "sidebar__account")}>
                {!authReady ? (
                    <div className={cx(styles, "sidebar__account-main")}>
                        <span className={cx(styles, "sidebar__avatar", "sidebar__avatar--guest")} aria-hidden="true">
                            <Loader2 size={15} className={cx(styles, "animate-spin")}/>
                        </span>
                        <div className={cx(styles, "sidebar__account-text")}>
                            <p className={cx(styles, "sidebar__account-name")}>正在同步身份…</p>
                            <p className={cx(styles, "sidebar__account-note")}>稍候即可开始对话</p>
                        </div>
                    </div>
                ) : account ? (
                    <>
                        <div className={cx(styles, "sidebar__account-main")}>
                            <span className={cx(styles, "sidebar__avatar")} aria-hidden="true">
                                {Array.from(account.username)[0]?.toUpperCase() ?? "U"}
                            </span>
                            <div className={cx(styles, "sidebar__account-text")}>
                                <p className={cx(styles, "sidebar__account-name")} title={account.username}>
                                    {account.username}
                                </p>
                                <p className={cx(styles, "sidebar__account-note")}>已登录 · 历史跟随账号</p>
                            </div>
                        </div>
                        <button
                            type="button"
                            className={cx(styles, "sidebar__account-logout")}
                            onClick={() => void handleLogoutClick()}
                            disabled={authBusy || processing}
                            aria-label="退出登录"
                            title={processing ? "回答生成中，请稍候" : "退出登录"}
                        >
                            {authBusy ? (
                                <Loader2 size={15} className={cx(styles, "animate-spin")}/>
                            ) : (
                                <LogOut size={15} strokeWidth={1.9}/>
                            )}
                        </button>
                    </>
                ) : (
                    <>
                        <div className={cx(styles, "sidebar__account-main")}>
                            <span className={cx(styles, "sidebar__avatar", "sidebar__avatar--guest")} aria-hidden="true">
                                <UserRound size={15} strokeWidth={1.9}/>
                            </span>
                            <div className={cx(styles, "sidebar__account-text")}>
                                <p className={cx(styles, "sidebar__account-name")}>游客试用中</p>
                                <p className={cx(styles, "sidebar__account-note")}>登录后同步历史会话</p>
                            </div>
                        </div>
                        <div className={cx(styles, "sidebar__account-actions")}>
                            <button
                                type="button"
                                className={cx(styles, "sidebar__auth-btn")}
                                onClick={() => onOpenAuth("login")}
                                disabled={authBusy || processing}
                            >
                                登录
                            </button>
                            <button
                                type="button"
                                className={cx(styles, "sidebar__auth-btn", "sidebar__auth-btn--primary")}
                                onClick={() => onOpenAuth("register")}
                                disabled={authBusy || processing}
                            >
                                注册
                            </button>
                        </div>
                    </>
                )}
                {accountError && (
                    <p className={cx(styles, "sidebar__error", "sidebar__account-error")} role="alert">
                        {accountError}
                    </p>
                )}
            </div>
        </aside>
    );
}
