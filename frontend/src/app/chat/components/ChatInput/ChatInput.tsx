"use client";

/**
 * 聊天输入组件：多行输入、图片选择（仅私厨）与模型选择。
 * 生成中发送按钮切换为停止按钮，输入框保持可用。
 */
import {useEffect, useRef, useState} from "react";
import type {KeyboardEvent} from "react";
import Image from "next/image";
import {ArrowUp, Brain, Image as ImageIcon, Square, X} from "lucide-react";
import {AgentPicker} from "@/app/chat/components/AgentPicker/AgentPicker";
import {ModelSelector} from "@/components/ModelSelector/ModelSelector";
import type {AgentKey} from "@/types/chat";
import styles from "./ChatInput.module.css";
import {cx} from "@/utils/classes";

interface ChatInputProps {
    onSend: (text: string, file?: File) => void;
    onStop?: () => void;
    processing?: boolean;
    disabled?: boolean;
    selectedModel: string;
    onModelChange: (model: string) => void;
    deepThinking: boolean;
    onDeepThinkingChange: (enabled: boolean) => void;
    agent: AgentKey;
    onAgentChange: (agent: AgentKey) => void;
    placeholder?: string;
    uploadLabel?: string;
    allowUpload?: boolean;
}

export function ChatInput({
    onSend,
    onStop,
    processing = false,
    disabled,
    selectedModel,
    onModelChange,
    deepThinking,
    onDeepThinkingChange,
    agent,
    onAgentChange,
    placeholder,
    uploadLabel,
    allowUpload = false,
}: ChatInputProps) {
    const [text, setText] = useState("");
    const [file, setFile] = useState<File | undefined>();
    const [previewUrl, setPreviewUrl] = useState<string>();
    const fileInputRef = useRef<HTMLInputElement>(null);
    const textareaRef = useRef<HTMLTextAreaElement>(null);
    const canUpload = allowUpload && Boolean(uploadLabel);

    useEffect(() => {
        return () => {
            if (previewUrl) URL.revokeObjectURL(previewUrl);
        };
    }, [previewUrl]);

    // 输入内容变化时自动增高，超过上限后内部滚动。
    useEffect(() => {
        const textarea = textareaRef.current;
        if (!textarea) return;
        textarea.style.height = "auto";
        textarea.style.height = `${Math.min(textarea.scrollHeight, 168)}px`;
    }, [text]);

    const resetFile = () => {
        setFile(undefined);
        setPreviewUrl(undefined);
        if (fileInputRef.current) {
            fileInputRef.current.value = "";
        }
    };

    const handleSend = () => {
        if (disabled || processing) return;
        const activeFile = canUpload ? file : undefined;
        if (!text.trim() && !activeFile) return;
        onSend(text.trim(), activeFile);
        setText("");
        resetFile();
    };

    const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            handleSend();
        }
    };

    const handleFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
        const selectedFile = event.target.files?.[0];
        if (selectedFile && selectedFile.type.startsWith("image/")) {
            setFile(selectedFile);
            setPreviewUrl(URL.createObjectURL(selectedFile));
        }
    };

    return (
        <div className={cx(styles, "composer")}>
            {canUpload && file && previewUrl && (
                <div className={cx(styles, "composer__preview")}>
                    <div className={cx(styles, "composer__thumb")}>
                        <Image
                            src={previewUrl}
                            alt={`待上传的图片（${uploadLabel ?? "图片"}）`}
                            width={68}
                            height={68}
                        />
                        <button
                            type="button"
                            onClick={resetFile}
                            className={cx(styles, "composer__remove")}
                            aria-label="移除图片"
                        >
                            <X size={12}/>
                        </button>
                    </div>
                </div>
            )}

            <div className={cx(styles, "composer__box")}>
                <textarea
                    ref={textareaRef}
                    value={text}
                    onChange={(event) => setText(event.target.value)}
                    onKeyDown={handleKeyDown}
                    placeholder={placeholder}
                    className={cx(styles, "composer__input")}
                    rows={1}
                    disabled={disabled}
                    aria-label={placeholder}
                />
                <div className={cx(styles, "composer__toolbar")}>
                    <div className={cx(styles, "composer__tools")}>
                        <AgentPicker
                            value={agent}
                            onChange={onAgentChange}
                            disabled={disabled}
                        />
                        {canUpload && (
                            <>
                                <button
                                    type="button"
                                    onClick={() => fileInputRef.current?.click()}
                                    className={cx(styles, "tool-button")}
                                    aria-label={uploadLabel}
                                    title={uploadLabel}
                                    disabled={disabled}
                                >
                                    <ImageIcon size={18} strokeWidth={1.8}/>
                                </button>
                                <input
                                    type="file"
                                    ref={fileInputRef}
                                    onChange={handleFileChange}
                                    accept="image/*"
                                    className={cx(styles, "hidden")}
                                    disabled={disabled}
                                />
                            </>
                        )}
                        <button
                            type="button"
                            onClick={() => onDeepThinkingChange(!deepThinking)}
                            className={cx(
                                styles,
                                "thinking-toggle",
                                deepThinking && "is-active"
                            )}
                            aria-pressed={deepThinking}
                            title={
                                deepThinking
                                    ? "深度思考已开启：模型先推理再回答（更慢、更耗 token）"
                                    : "深度思考已关闭：模型直接回答（更快）"
                            }
                            disabled={disabled}
                        >
                            <Brain size={14} strokeWidth={1.9}/>
                            <span>深度思考</span>
                        </button>
                        <ModelSelector
                            value={selectedModel}
                            onChange={onModelChange}
                            disabled={disabled}
                        />
                    </div>
                    <div className={cx(styles, "composer__actions")}>
                        <span className={cx(styles, "composer__hint")}>
                            {processing ? "生成中，可随时停止" : "Enter 发送 · Shift + Enter 换行"}
                        </span>
                        {processing ? (
                            <button
                                type="button"
                                onClick={onStop}
                                className={cx(styles, "stop-button")}
                                aria-label="停止生成"
                                title="停止生成"
                            >
                                <Square size={13} strokeWidth={0} fill="currentColor"/>
                            </button>
                        ) : (
                            <button
                                type="button"
                                onClick={handleSend}
                                disabled={disabled || (!text.trim() && !(canUpload && file))}
                                className={cx(styles, "send-button")}
                                aria-label="发送"
                            >
                                <ArrowUp size={18} strokeWidth={2}/>
                            </button>
                        )}
                    </div>
                </div>
            </div>
        </div>
    );
}
