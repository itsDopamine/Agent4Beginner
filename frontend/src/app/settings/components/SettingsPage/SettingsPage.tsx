"use client";

/**
 * 个人中心：资料头 + 列表式设置入口。昵称就地编辑，密码走弹窗，页面本身不放表单。
 * 与对话页共用 root layout 的账号态。
 */
import {useEffect, useState} from "react";
import type {KeyboardEvent} from "react";
import Link from "next/link";
import {
    ArrowLeft,
    Check,
    ChevronRight,
    KeyRound,
    Loader2,
    LogOut,
    Pencil,
    UserRound,
    X,
} from "lucide-react";
import {useAuth} from "@/app/components/AuthProvider";
import {CHAT_HOME_HREF} from "@/config/routes";
import {EditDialog} from "@/app/settings/components/EditDialog";
import type {EditField} from "@/app/settings/components/EditDialog";
import {RagMaintenance} from "@/app/settings/components/RagMaintenance";
import styles from "./SettingsPage.module.css";
import {cx} from "@/utils/classes";

const USERNAME_MIN = 2;
const USERNAME_MAX = 32;
const PASSWORD_MIN = 6;
const PASSWORD_MAX = 128;
const RAG_MAINTENANCE_ENABLED = process.env.NEXT_PUBLIC_RAG_ONLINE_UPDATE === "true";
const RAG_PROFILE_IDS = (process.env.NEXT_PUBLIC_RAG_PROFILES || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);

const PASSWORD_FIELDS: EditField[] = [
    {key: "current", label: "当前密码", type: "password", autoComplete: "current-password"},
    {key: "next", label: "新密码", type: "password", autoComplete: "new-password"},
    {key: "confirm", label: "确认新密码", type: "password", autoComplete: "new-password"},
];

// 与后端 _normalize_username 对齐：长度、空白、控制字符。
function validateUsername(value: string): string {
    const display = value.trim();
    if (display.length < USERNAME_MIN || display.length > USERNAME_MAX) {
        return `用户名长度需为 ${USERNAME_MIN}-${USERNAME_MAX} 个字符`;
    }
    if (/[\s\u0000-\u001f\u007f]/.test(display)) {
        return "用户名不能包含空白或控制字符";
    }
    return "";
}

export function SettingsPage() {
    const {
        account,
        authenticated,
        authReady,
        authBusy,
        openAuth,
        handleLogout,
        handleRename,
        handleChangePassword,
    } = useAuth();

    const [editingName, setEditingName] = useState(false);
    const [nameDraft, setNameDraft] = useState("");
    const [nameError, setNameError] = useState("");
    const [passwordOpen, setPasswordOpen] = useState(false);
    const [logoutBusy, setLogoutBusy] = useState(false);
    const [logoutError, setLogoutError] = useState("");
    const [toast, setToast] = useState("");

    useEffect(() => {
        if (!toast) return;
        const timer = setTimeout(() => setToast(""), 3000);
        return () => clearTimeout(timer);
    }, [toast]);
    useEffect(() => {
        if (!logoutError) return;
        const timer = setTimeout(() => setLogoutError(""), 4000);
        return () => clearTimeout(timer);
    }, [logoutError]);

    const initial = Array.from(account?.username ?? "?")[0]?.toUpperCase() ?? "?";

    const startEditName = () => {
        setNameDraft(account?.username ?? "");
        setNameError("");
        setEditingName(true);
    };

    const cancelEditName = () => {
        setEditingName(false);
        setNameDraft("");
        setNameError("");
    };

    const saveName = async () => {
        const error = validateUsername(nameDraft);
        if (error) {
            setNameError(error);
            return;
        }
        const result = await handleRename(nameDraft.trim());
        if (!result.ok) {
            setNameError(result.error ?? "修改昵称失败");
            return;
        }
        setEditingName(false);
        setNameDraft("");
        setNameError("");
        setToast("昵称已更新");
    };

    const onNameKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
        if (event.key === "Enter") {
            event.preventDefault();
            if (!authBusy) void saveName();
        } else if (event.key === "Escape") {
            event.preventDefault();
            cancelEditName();
        }
    };

    const onSubmitPassword = async (values: Record<string, string>) => {
        if (values.next.length < PASSWORD_MIN) {
            return {ok: false, error: `新密码至少 ${PASSWORD_MIN} 位`};
        }
        if (values.next.length > PASSWORD_MAX) {
            return {ok: false, error: "新密码过长"};
        }
        if (!values.next.trim()) return {ok: false, error: "密码不能全为空白字符"};
        if (values.next !== values.confirm) return {ok: false, error: "两次输入的新密码不一致"};
        const result = await handleChangePassword(values.current, values.next);
        if (result.ok) {
            setPasswordOpen(false);
            setToast("密码已更新");
        }
        return result;
    };

    const onLogoutClick = async () => {
        setLogoutError("");
        setLogoutBusy(true);
        const result = await handleLogout();
        setLogoutBusy(false);
        if (!result.ok) setLogoutError(result.error ?? "退出登录失败，请稍后重试");
    };

    return (
        <main className={cx(styles, "settings")}>
            <div className={cx(styles, "wrap")}>
                <header className={cx(styles, "header")}>
                    <Link href={CHAT_HOME_HREF} className={cx(styles, "back")}>
                        <ArrowLeft size={15} strokeWidth={2}/>
                        <span>返回对话</span>
                    </Link>
                    <h1 className={cx(styles, "title")}>个人中心</h1>
                    <p className={cx(styles, "subtitle")}>管理你的账号资料与安全设置</p>
                </header>

                {!authReady ? (
                    <p className={cx(styles, "loading")}>正在同步身份…</p>
                ) : !authenticated ? (
                    <section className={cx(styles, "card", "guest")}>
                        <span className={cx(styles, "guest__icon")}>
                            <UserRound size={22}/>
                        </span>
                        <h2>登录后管理你的账号</h2>
                        <p>当前为游客试用。登录后可修改用户名与密码，历史会话也会跟随账号同步。</p>
                        <button
                            type="button"
                            className={cx(styles, "primaryBtn")}
                            onClick={() => openAuth("login")}
                        >
                            登录 / 注册
                        </button>
                    </section>
                ) : (
                    <>
                        <section className={cx(styles, "profile")}>
                            <span className={cx(styles, "avatar")} aria-hidden="true">{initial}</span>
                            <div className={cx(styles, "profile__info")}>
                                <div className={cx(styles, "profile__nameRow")}>
                                    {editingName ? (
                                        <div className={cx(styles, "nameEdit")}>
                                            <input
                                                className={cx(styles, "nameEdit__input")}
                                                value={nameDraft}
                                                onChange={(event) => {
                                                    setNameDraft(event.target.value);
                                                    if (nameError) setNameError("");
                                                }}
                                                onKeyDown={onNameKeyDown}
                                                maxLength={USERNAME_MAX}
                                                autoFocus
                                                disabled={authBusy}
                                                aria-label="新昵称"
                                            />
                                            <button
                                                type="button"
                                                className={cx(styles, "nameEdit__btn")}
                                                onClick={() => void saveName()}
                                                disabled={authBusy}
                                                aria-label="保存昵称"
                                                title="保存"
                                            >
                                                <Check size={15}/>
                                            </button>
                                            <button
                                                type="button"
                                                className={cx(styles, "nameEdit__btn")}
                                                onClick={cancelEditName}
                                                disabled={authBusy}
                                                aria-label="取消修改"
                                                title="取消"
                                            >
                                                <X size={15}/>
                                            </button>
                                        </div>
                                    ) : (
                                        <>
                                            <span className={cx(styles, "profile__name")}>{account?.username}</span>
                                            <button
                                                type="button"
                                                className={cx(styles, "profile__edit")}
                                                onClick={startEditName}
                                                disabled={authBusy}
                                                aria-label="修改昵称"
                                                title="修改昵称"
                                            >
                                                <Pencil size={14}/>
                                            </button>
                                        </>
                                    )}
                                </div>
                                {nameError ? (
                                    <p className={cx(styles, "error", "error--inline")} role="alert">{nameError}</p>
                                ) : (
                                    <p className={cx(styles, "profile__note")}>已登录 · 历史跟随账号</p>
                                )}
                            </div>
                        </section>

                        <section className={cx(styles, "group")}>
                            <button
                                type="button"
                                className={cx(styles, "row")}
                                onClick={() => setPasswordOpen(true)}
                                disabled={authBusy}
                            >
                                <span className={cx(styles, "row__icon")}>
                                    <KeyRound size={17}/>
                                </span>
                                <span className={cx(styles, "row__text")}>
                                    <span className={cx(styles, "row__title")}>修改密码</span>
                                    <span className={cx(styles, "row__value")}>定期更换以保障账号安全</span>
                                </span>
                                <ChevronRight size={17} className={cx(styles, "row__arrow")}/>
                            </button>
                        </section>

                        {RAG_MAINTENANCE_ENABLED && (
                            <RagMaintenance
                                ragId={RAG_PROFILE_IDS[0] || "genshin"}
                                ragIds={RAG_PROFILE_IDS}
                            />
                        )}

                        <section className={cx(styles, "group")}>
                            <button
                                type="button"
                                className={cx(styles, "row", "row--danger")}
                                onClick={() => void onLogoutClick()}
                                disabled={authBusy || logoutBusy}
                            >
                                <span className={cx(styles, "row__icon")}>
                                    {logoutBusy ? <Loader2 size={17} className="animate-spin"/> : <LogOut size={17}/>}
                                </span>
                                <span className={cx(styles, "row__text")}>
                                    <span className={cx(styles, "row__title")}>退出登录</span>
                                </span>
                                <ChevronRight size={17} className={cx(styles, "row__arrow")}/>
                            </button>
                            {logoutError && (
                                <p className={cx(styles, "error")} role="alert">{logoutError}</p>
                            )}
                        </section>
                    </>
                )}
            </div>

            {toast && <div className={cx(styles, "toast")} role="status">{toast}</div>}

            {passwordOpen && (
                <EditDialog
                    title="修改密码"
                    description="修改后当前登录保持有效，请牢记新密码。"
                    fields={PASSWORD_FIELDS}
                    busy={authBusy}
                    submitLabel="确认修改"
                    onClose={() => setPasswordOpen(false)}
                    onSubmit={onSubmitPassword}
                />
            )}
        </main>
    );
}
