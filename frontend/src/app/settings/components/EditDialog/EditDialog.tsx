"use client";

/**
 * 设置项编辑弹窗：标题 + 若干输入字段 + 错误提示 + 提交按钮。
 * 供个人中心的「修改昵称 / 修改密码」复用。
 */
import {useEffect, useState} from "react";
import type {FormEvent} from "react";
import {Loader2, X} from "lucide-react";
import styles from "./EditDialog.module.css";
import {cx} from "@/utils/classes";

export interface EditField {
    key: string;
    label: string;
    type?: string;
    placeholder?: string;
    autoComplete?: string;
    initialValue?: string;
}

interface EditDialogProps {
    title: string;
    description?: string;
    fields: EditField[];
    busy: boolean;
    submitLabel: string;
    onClose: () => void;
    onSubmit: (values: Record<string, string>) => Promise<{ok: boolean; error?: string}>;
}

export function EditDialog({
    title,
    description,
    fields,
    busy,
    submitLabel,
    onClose,
    onSubmit,
}: EditDialogProps) {
    const [values, setValues] = useState<Record<string, string>>(() =>
        Object.fromEntries(fields.map((field) => [field.key, field.initialValue ?? ""]))
    );
    const [error, setError] = useState("");

    useEffect(() => {
        const handleKeyDown = (event: KeyboardEvent) => {
            if (event.key === "Escape" && !busy) onClose();
        };
        window.addEventListener("keydown", handleKeyDown);
        return () => window.removeEventListener("keydown", handleKeyDown);
    }, [busy, onClose]);

    const handleSubmit = async (event: FormEvent) => {
        event.preventDefault();
        if (busy) return;
        setError("");
        const result = await onSubmit(values);
        if (!result.ok) {
            setError(result.error ?? "保存失败，请稍后重试");
        }
    };

    return (
        <div
            className={cx(styles, "backdrop")}
            onClick={() => {
                if (!busy) onClose();
            }}
        >
            <div
                className={cx(styles, "dialog")}
                role="dialog"
                aria-modal="true"
                aria-labelledby="edit-dialog-title"
                onClick={(event) => event.stopPropagation()}
            >
                <div className={cx(styles, "head")}>
                    <h2 id="edit-dialog-title" className={cx(styles, "title")}>{title}</h2>
                    <button
                        type="button"
                        className={cx(styles, "close")}
                        onClick={onClose}
                        disabled={busy}
                        aria-label="关闭弹窗"
                    >
                        <X size={18}/>
                    </button>
                </div>
                {description && <p className={cx(styles, "desc")}>{description}</p>}

                <form className={cx(styles, "form")} onSubmit={handleSubmit} noValidate>
                    {fields.map((field, index) => (
                        <label key={field.key} className={cx(styles, "field")}>
                            <span className={cx(styles, "label")}>{field.label}</span>
                            <input
                                type={field.type ?? "text"}
                                className={cx(styles, "input")}
                                value={values[field.key] ?? ""}
                                onChange={(event) => {
                                    setValues((prev) => ({...prev, [field.key]: event.target.value}));
                                    if (error) setError("");
                                }}
                                placeholder={field.placeholder}
                                autoComplete={field.autoComplete}
                                autoFocus={index === 0}
                                maxLength={128}
                                disabled={busy}
                            />
                        </label>
                    ))}

                    {error && (
                        <p className={cx(styles, "error")} role="alert">{error}</p>
                    )}

                    <button type="submit" className={cx(styles, "submit")} disabled={busy}>
                        {busy && <Loader2 size={15} className="animate-spin"/>}
                        <span>{busy ? "正在保存…" : submitLabel}</span>
                    </button>
                </form>
            </div>
        </div>
    );
}
