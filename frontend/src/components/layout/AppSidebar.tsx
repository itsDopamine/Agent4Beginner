"use client";

/**
 * 历史会话侧栏：Agent 切换、新建会话、搜索与按时间分组的历史列表。
 * 桌面端常驻左侧，移动端作为抽屉滑出。
 */
import {useEffect, useMemo, useState} from "react";
import {ChefHat, Compass, Plus, Search, Trash2, X} from "lucide-react";
import {AGENT_ORDER} from "@/config/agents";
import {formatSessionTime, sessionGroupOf, startOfToday} from "@/utils/format";
import type {SessionGroupKey} from "@/utils/format";
import type {AgentConfig, AgentKey, ChatSession} from "@/types/chat";

const GROUP_ORDER: SessionGroupKey[] = ["today", "week", "older"];
const GROUP_LABELS: Record<SessionGroupKey, string> = {
    today: "今天",
    week: "近 7 天",
    older: "更早",
};

interface AppSidebarProps {
    activeAgent: AgentKey;
    agents: Record<AgentKey, AgentConfig>;
    sessions: ChatSession[];
    activeThreadId: string;
    processing: boolean;
    open: boolean;
    onSelectAgent: (agent: AgentKey) => void;
    onSelectSession: (threadId: string) => void;
    onNewChat: () => void;
    onDeleteSession: (threadId: string) => void;
    onClose: () => void;
}

export function AppSidebar({
    activeAgent,
    agents,
    sessions,
    activeThreadId,
    processing,
    open,
    onSelectAgent,
    onSelectSession,
    onNewChat,
    onDeleteSession,
    onClose,
}: AppSidebarProps) {
    const [query, setQuery] = useState("");
    const config = agents[activeAgent];
    const BrandIcon = activeAgent === "chef" ? ChefHat : Compass;

    useEffect(() => {
        if (!open) return;
        const handleKeyDown = (event: KeyboardEvent) => {
            if (event.key === "Escape") onClose();
        };
        window.addEventListener("keydown", handleKeyDown);
        return () => window.removeEventListener("keydown", handleKeyDown);
    }, [open, onClose]);

    const today = startOfToday();
    const groups = useMemo(() => {
        const normalized = query.trim().toLowerCase();
        const filtered = [...sessions]
            .filter(
                (session) =>
                    !normalized ||
                    session.title.toLowerCase().includes(normalized) ||
                    session.preview.toLowerCase().includes(normalized)
            )
            .sort((a, b) => b.updatedAt - a.updatedAt);
        const buckets: Record<SessionGroupKey, ChatSession[]> = {
            today: [],
            week: [],
            older: [],
        };
        for (const session of filtered) {
            buckets[sessionGroupOf(session.updatedAt, today)].push(session);
        }
        return GROUP_ORDER.map((key) => ({
            key,
            label: GROUP_LABELS[key],
            items: buckets[key],
        })).filter((group) => group.items.length > 0);
    }, [sessions, query, today]);

    return (
        <aside className={`sidebar ${open ? "is-open" : ""}`} aria-label="历史会话">
            <div className="sidebar__header">
                <div className="sidebar__brand">
                    <div className="brand-mark">
                        <BrandIcon size={19} strokeWidth={1.8}/>
                    </div>
                    <div className="sidebar__brand-text">
                        <p className="sidebar__eyebrow">{config.eyebrow}</p>
                        <p className="sidebar__name">{config.name}</p>
                    </div>
                </div>
                <button
                    type="button"
                    className="icon-button sidebar__close"
                    onClick={onClose}
                    aria-label="收起历史会话"
                >
                    <X size={18}/>
                </button>
            </div>

            <div className="sidebar__controls">
                <nav className="agent-tabs" aria-label="切换 Agent">
                    {AGENT_ORDER.map((key) => {
                        const item = agents[key];
                        const active = key === activeAgent;
                        const Icon = key === "chef" ? ChefHat : Compass;
                        return (
                            <button
                                key={key}
                                type="button"
                                className={`agent-tab ${active ? "is-active" : ""}`}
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
                    className="sidebar__new-chat"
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

                <label className="session-search">
                    <Search
                        size={14}
                        strokeWidth={1.9}
                        className="session-search__icon"
                        aria-hidden="true"
                    />
                    <input
                        type="text"
                        className="session-search__input"
                        value={query}
                        onChange={(event) => setQuery(event.target.value)}
                        placeholder="搜索历史会话…"
                        aria-label="搜索历史会话"
                    />
                </label>
            </div>

            <div className="sidebar__list">
                {groups.length === 0 ? (
                    <p className="sidebar__empty">
                        {sessions.length === 0
                            ? "还没有历史会话\n开始聊天后会自动保留在这里"
                            : "没有找到匹配的会话"}
                    </p>
                ) : (
                    groups.map((group) => (
                        <section key={group.key} className="session-group" aria-label={group.label}>
                            <h2 className="session-group__label">{group.label}</h2>
                            <ul className="session-group__items">
                                {group.items.map((session) => {
                                    const active = session.threadId === activeThreadId;
                                    return (
                                        <li
                                            key={session.threadId}
                                            className={`session-item ${active ? "is-active" : ""}`}
                                        >
                                            <button
                                                type="button"
                                                className="session-item__select"
                                                onClick={() => {
                                                    onSelectSession(session.threadId);
                                                    onClose();
                                                }}
                                                disabled={processing}
                                                aria-current={active ? "true" : undefined}
                                                title={session.title}
                                            >
                                                <span className="session-item__title">
                                                    {session.title}
                                                </span>
                                                <span className="session-item__meta">
                                                    <span className="session-item__time">
                                                        {formatSessionTime(session.updatedAt, today)}
                                                    </span>
                                                    {session.preview && (
                                                        <span className="session-item__preview">
                                                            · {session.preview}
                                                        </span>
                                                    )}
                                                </span>
                                            </button>
                                            <button
                                                type="button"
                                                className="session-item__delete"
                                                onClick={() => onDeleteSession(session.threadId)}
                                                disabled={processing}
                                                aria-label={`删除会话：${session.title}`}
                                                title="删除会话"
                                            >
                                                <Trash2 size={14} strokeWidth={1.8}/>
                                            </button>
                                        </li>
                                    );
                                })}
                            </ul>
                        </section>
                    ))
                )}
            </div>

            <p className="sidebar__footer">历史会话保存在本地服务，换端口或地址也能看到</p>
        </aside>
    );
}
