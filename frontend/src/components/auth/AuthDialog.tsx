"use client";

/**
 * 账号弹窗：本地用户名 + 密码登录/注册。
 * 游客可先试用，登录或注册成功后由 useChat 统一刷新账号会话并合并游客历史。
 */
import {useEffect, useState} from "react";
import type {FormEvent} from "react";
import {Loader2, LogIn, UserPlus, X} from "lucide-react";
import type {AuthActionResult} from "@/types/auth";
import styles from "./AuthDialog.module.css";
import {cx} from "@/utils/classes";

export type AuthMode = "login" | "register";

interface AuthDialogProps {
    mode: AuthMode;
    busy: boolean;
    onModeChange: (mode: AuthMode) => void;
    onClose: () => void;
    onLogin: (username: string, password: string) => Promise<AuthActionResult>;
    onRegister: (username: string, password: string) => Promise<AuthActionResult>;
}

const USERNAME_MIN = 2;
const USERNAME_MAX = 32;
const PASSWORD_MIN = 6;
const PASSWORD_MAX = 128;

function validateForm(
    mode: AuthMode,
    username: string,
    password: string,
    confirm: string
): string {
    if (!username) return "请输入用户名";
    if (mode === "register") {
        if (username.length < USERNAME_MIN || username.length > USERNAME_MAX) {
            return `用户名长度需为 ${USERNAME_MIN}-${USERNAME_MAX} 个字符`;
        }
        if (/\s/.test(username)) return "用户名不能包含空白字符";
        if (/[\u0000-\u001f\u007f]/.test(username)) return "用户名不能包含控制字符";
        if (!password) return "请输入密码";
        if (password.length < PASSWORD_MIN || password.length > PASSWORD_MAX) {
            return `密码长度需为 ${PASSWORD_MIN}-${PASSWORD_MAX} 个字符`;
        }
        if (!password.trim()) return "密码不能全为空白字符";
        if (password !== confirm) return "两次输入的密码不一致";
        return "";
    }
    if (!password) return "请输入密码";
    return "";
}

export function AuthDialog({
    mode,
    busy,
    onModeChange,
    onClose,
    onLogin,
    onRegister,
}: AuthDialogProps) {
    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");
    const [confirm, setConfirm] = useState("");
    const [error, setError] = useState("");

    useEffect(() => {
        const handleKeyDown = (event: KeyboardEvent) => {
            if (event.key === "Escape" && !busy) onClose();
        };
        window.addEventListener("keydown", handleKeyDown);
        return () => window.removeEventListener("keydown", handleKeyDown);
    }, [busy, onClose]);

    const isRegister = mode === "register";
    const title = isRegister ? "注册本地账号" : "登录账号";
    const subtitle = isRegister
        ? "首次注册的账号会继承本地旧会话，游客会话也会自动合并。"
        : "登录后，本机游客会话会合并到账号；换设备登录也能看到绑定数据。";

    const handleSubmit = async (event: FormEvent) => {
        event.preventDefault();
        if (busy) return;
        const name = username.trim();
        const validationError = validateForm(mode, name, password, confirm);
        if (validationError) {
            setError(validationError);
            return;
        }
        setError("");
        const result = isRegister
            ? await onRegister(name, password)
            : await onLogin(name, password);
        if (!result.ok) {
            setError(result.error ?? (isRegister ? "注册失败，请稍后重试。" : "登录失败，请稍后重试。"));
            return;
        }
        onClose();
    };

    return (
        <div
            className={cx(styles, "auth-backdrop")}
            onClick={() => {
                if (!busy) onClose();
            }}
        >
            <div
                className={cx(styles, "auth-dialog")}
                role="dialog"
                aria-modal="true"
                aria-labelledby="auth-dialog-title"
                onClick={(event) => event.stopPropagation()}
            >
                <div className={cx(styles, "auth-dialog__head")}>
                    <div>
                        <p className={cx(styles, "auth-dialog__eyebrow")}>Account Note</p>
                        <h2 id="auth-dialog-title" className={cx(styles, "auth-dialog__title")}>
                            {title}
                        </h2>
                    </div>
                    <button
                        type="button"
                        className={cx(styles, "auth-dialog__close")}
                        onClick={onClose}
                        disabled={busy}
                        aria-label="关闭账号弹窗"
                    >
                        <X size={18}/>
                    </button>
                </div>

                <div className={cx(styles, "auth-tabs")} role="tablist" aria-label="登录或注册">
                    <button
                        type="button"
                        role="tab"
                        aria-selected={mode === "login"}
                        className={cx(styles, "auth-tab", mode === "login" && "is-active")}
                        onClick={() => {
                            setError("");
                            onModeChange("login");
                        }}
                        disabled={busy}
                    >
                        <LogIn size={14} strokeWidth={1.9}/>
                        <span>登录</span>
                    </button>
                    <button
                        type="button"
                        role="tab"
                        aria-selected={mode === "register"}
                        className={cx(styles, "auth-tab", mode === "register" && "is-active")}
                        onClick={() => {
                            setError("");
                            onModeChange("register");
                        }}
                        disabled={busy}
                    >
                        <UserPlus size={14} strokeWidth={1.9}/>
                        <span>注册</span>
                    </button>
                </div>

                <p className={cx(styles, "auth-dialog__subtitle")}>{subtitle}</p>

                <form className={cx(styles, "auth-form")} onSubmit={handleSubmit} noValidate>
                    <label className={cx(styles, "auth-field")}>
                        <span className={cx(styles, "auth-field__label")}>用户名</span>
                        <input
                            type="text"
                            className={cx(styles, "auth-field__input")}
                            value={username}
                            onChange={(event) => {
                                setUsername(event.target.value);
                                if (error) setError("");
                            }}
                            autoFocus
                            autoComplete="username"
                            autoCapitalize="off"
                            spellCheck={false}
                            maxLength={USERNAME_MAX}
                            placeholder={isRegister ? "2-32 个字符，不含空白" : "输入用户名"}
                            disabled={busy}
                        />
                    </label>

                    <label className={cx(styles, "auth-field")}>
                        <span className={cx(styles, "auth-field__label")}>密码</span>
                        <input
                            type="password"
                            className={cx(styles, "auth-field__input")}
                            value={password}
                            onChange={(event) => {
                                setPassword(event.target.value);
                                if (error) setError("");
                            }}
                            autoComplete={isRegister ? "new-password" : "current-password"}
                            maxLength={PASSWORD_MAX}
                            placeholder={isRegister ? "至少 6 位" : "输入密码"}
                            disabled={busy}
                        />
                    </label>

                    {isRegister && (
                        <label className={cx(styles, "auth-field")}>
                            <span className={cx(styles, "auth-field__label")}>确认密码</span>
                            <input
                                type="password"
                                className={cx(styles, "auth-field__input")}
                                value={confirm}
                                onChange={(event) => {
                                    setConfirm(event.target.value);
                                    if (error) setError("");
                                }}
                                autoComplete="new-password"
                                maxLength={PASSWORD_MAX}
                                placeholder="再输入一次密码"
                                disabled={busy}
                            />
                        </label>
                    )}

                    {error && (
                        <p className={cx(styles, "auth-dialog__error")} role="alert">
                            {error}
                        </p>
                    )}

                    <button type="submit" className={cx(styles, "auth-submit")} disabled={busy}>
                        {busy ? (
                            <Loader2 size={15} className={cx(styles, "animate-spin")}/>
                        ) : isRegister ? (
                            <UserPlus size={15} strokeWidth={2}/>
                        ) : (
                            <LogIn size={15} strokeWidth={2}/>
                        )}
                        <span>{busy ? "正在处理…" : isRegister ? "注册并登录" : "登录"}</span>
                    </button>
                </form>

                <p className={cx(styles, "auth-dialog__footnote")}>
                    账号与历史会话保存在本地服务，不接入第三方登录；登录即表示这台设备会使用当前账号。
                </p>
            </div>
        </div>
    );
}
