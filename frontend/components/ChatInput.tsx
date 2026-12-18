/* eslint-disable @next/next/no-img-element -- 本地 blob 预览图无需走 next/image 优化 */
/**
 * 聊天输入组件
 */
import {useState, useEffect, useRef, KeyboardEvent} from "react";
import {ArrowUp, Image as ImageIcon, X} from "lucide-react";
import {ModelSelector} from "@/components/ModelSelector";

interface ChatInputProps {
    onSend: (text: string, file?: File) => void;
    disabled?: boolean;
    selectedModel: string;
    onModelChange: (model: string) => void;
    agent?: "chef" | "genshin";
    placeholder?: string;
    uploadLabel?: string;
}

export function ChatInput({
    onSend,
    disabled,
    selectedModel,
    onModelChange,
    agent = "chef",
    placeholder = "说说食材，或拍照…",
    uploadLabel = "上传食材图片",
}: ChatInputProps) {
    const [text, setText] = useState("");
    const [file, setFile] = useState<File | undefined>();
    const [previewUrl, setPreviewUrl] = useState<string>();
    const fileInputRef = useRef<HTMLInputElement>(null);

    useEffect(() => {
        return () => {
            if (previewUrl) {
                URL.revokeObjectURL(previewUrl);
            }
        };
    }, [previewUrl]);

    const handleSend = () => {
        if (text.trim() || file) {
            onSend(text.trim(), file);
            setText("");
            setFile(undefined);
            setPreviewUrl(undefined);
            if (fileInputRef.current) {
                fileInputRef.current.value = "";
            }
        }
    };

    const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            handleSend();
        }
    };

    const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        const selectedFile = e.target.files?.[0];
        if (selectedFile && selectedFile.type.startsWith("image/")) {
            setFile(selectedFile);
            setPreviewUrl(URL.createObjectURL(selectedFile));
        }
    };

    const handleRemoveFile = () => {
        setFile(undefined);
        setPreviewUrl(undefined);
        if (fileInputRef.current) {
            fileInputRef.current.value = "";
        }
    };

    return (
        <div>
            {file && previewUrl && (
                <div className="preview-thumb">
                    <img src={previewUrl} alt={`待上传的图片（${uploadLabel}）`}/>
                    <button
                        type="button"
                        onClick={handleRemoveFile}
                        className="preview-remove"
                        aria-label="移除图片"
                    >
                        <X size={12}/>
                    </button>
                </div>
            )}

            <div className="composer-row">
                <ModelSelector
                    key={agent}
                    value={selectedModel}
                    onChange={onModelChange}
                    disabled={disabled}
                    agent={agent}
                />
                <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="composer-icon"
                    aria-label={uploadLabel}
                    title={uploadLabel}
                    disabled={disabled}
                >
                    <ImageIcon size={19} strokeWidth={1.8}/>
                </button>
                <input
                    type="file"
                    ref={fileInputRef}
                    onChange={handleFileChange}
                    accept="image/*"
                    className="hidden"
                    disabled={disabled}
                />
                <textarea
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={handleKeyDown}
                    placeholder={placeholder}
                    className="composer-input"
                    rows={1}
                    disabled={disabled}
                />
                <button
                    type="button"
                    onClick={handleSend}
                    disabled={disabled || (!text.trim() && !file)}
                    className="send-button"
                    aria-label="发送"
                >
                    <ArrowUp size={19} strokeWidth={2}/>
                </button>
            </div>
            <p className="composer-hint">Enter 发送 · Shift + Enter 换行</p>
        </div>
    );
}
