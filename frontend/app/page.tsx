"use client";

import {useState, useEffect, useRef} from "react";
import {Message} from "@/types/chat";
import {ChatMessage} from "@/components/ChatMessage";
import {ChatInput} from "@/components/ChatInput";
import {uploadImage, streamChat, getChatHistory, clearChatHistory} from "@/lib/api";
import {generateUUID} from "@/lib/utils";
import {Camera, ChefHat, Plus} from "lucide-react";

export default function Home() {
    const [messages, setMessages] = useState<Message[]>([]);
    const [processing, setProcessing] = useState(false);
    const [threadId, setThreadId] = useState<string>("");
    const [selectedModel, setSelectedModel] = useState<string>("");
    const messagesEndRef = useRef<HTMLDivElement>(null);
    const messageIdCounter = useRef(0);

    // 加载历史消息
    const loadHistory = async (id: string) => {
        try {
            const history = await getChatHistory(id);
            if (history && history.length > 0) {
                const loadedMessages: Message[] = history.map((msg, index) => {
                    // 处理多模态消息
                    let content = "";
                    let imageUrl: string | undefined;

                    if (typeof msg.content === 'string') {
                        content = msg.content;
                    } else if (Array.isArray(msg.content)) {
                        // 提取文本和图片
                        const parts = msg.content as { type: string; text?: string; url?: string }[];
                        for (const part of parts) {
                            if (part.type === 'text' && part.text) {
                                content += part.text;
                            } else if (part.type === 'image' && part.url) {
                                imageUrl = part.url;
                            }
                        }
                    }

                    return {
                        id: `history_${index}_${Date.now()}`,
                        role: msg.role as "user" | "assistant",
                        content,
                        imageUrl,
                        timestamp: Date.now() - (history.length - index) * 1000,
                    };
                });
                setMessages(loadedMessages);
                messageIdCounter.current = loadedMessages.length;
            }
        } catch (error) {
            console.error("加载历史消息失败:", error);
        }
    };

    // 页面加载时从 localStorage 读取或生成 thread_id 并加载历史
    useEffect(() => {
        // 从 localStorage 获取 thread_id，不存在则生成新的
        let storedThreadId = localStorage.getItem("thread_id");
        if (!storedThreadId) {
            storedThreadId = generateUUID();
            localStorage.setItem("thread_id", storedThreadId);
        }
        setThreadId(storedThreadId);
        loadHistory(storedThreadId);
    }, []);

    // 新建会话
    const handleNewChat = async () => {
        // 清空当前会话历史
        if (threadId) {
            try {
                await clearChatHistory(threadId);
            } catch (error) {
                console.error("清空历史失败:", error);
            }
        }
        // 生成新 thread_id 并保存到 localStorage
        const newThreadId = generateUUID();
        localStorage.setItem("thread_id", newThreadId);
        setThreadId(newThreadId);
        // 清空消息
        setMessages([]);
        messageIdCounter.current = 0;
    };

    // 滚动到底部
    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({behavior: "smooth"});
    }, [messages]);

    // 添加消息
    const addMessage = (message: Omit<Message, "id" | "timestamp">) => {
        messageIdCounter.current += 1;
        const newMessage: Message = {
            ...message,
            id: `msg_${messageIdCounter.current}_${Date.now()}`,
            timestamp: Date.now(),
        };
        setMessages((prev) => [...prev, newMessage]);
        return newMessage;
    };

    // 处理发送消息
    const handleSend = async (text: string, file?: File) => {
        if (processing) return;

        let imageUrl: string | undefined;

        // 如果有图片，先上传
        if (file) {
            try {
                imageUrl = await uploadImage(file);
            } catch (error) {
                console.error("图片上传失败:", error);
                addMessage({
                    role: "assistant",
                    content: error instanceof Error ? error.message : "图片上传失败，请稍后重试。",
                });
                return;
            }
        }

        // 添加用户消息
        addMessage({
            role: "user",
            content: text || "上传了一张食材图片",
            imageUrl,
        });

        setProcessing(true);

        // 添加助手消息（流式输出）
        const assistantMessageId = addMessage({
            role: "assistant",
            content: "",
            streaming: true,
        }).id;

        try {
            await streamChat(
                text || "这是我冰箱里的食物，帮我看看能做什么佳肴？",
                (chunk) => {
                    // 更新消息内容
                    setMessages((prev) =>
                        prev.map((msg) =>
                            msg.id === assistantMessageId
                                ? {...msg, content: msg.content + chunk}
                                : msg
                        )
                    );
                }, imageUrl,
                (error) => {
                    console.error("聊天失败:", error);
                    setMessages((prev) =>
                        prev.map((msg) =>
                            msg.id === assistantMessageId
                                ? {
                                    ...msg,
                                    content: msg.content + `\n[错误]: ${error.message}`,
                                    streaming: false,
                                }
                                : msg
                        )
                    );
                },
                () => {
                    // 流式输出完成
                    setMessages((prev) =>
                        prev.map((msg) =>
                            msg.id === assistantMessageId
                                ? {...msg, streaming: false}
                                : msg
                        )
                    );
                },
                threadId,
                selectedModel
            );
        } finally {
            setProcessing(false);
        }
    };

    return (
        <div className="min-h-screen text-ink">
            <header className="site-header">
                <div className="header-inner">
                    <div className="flex items-center gap-3">
                        <div className="brand-mark">
                            <ChefHat size={20} strokeWidth={1.8}/>
                        </div>
                        <div>
                            <p className="eyebrow">Kitchen Note</p>
                            <h1 className="display-title">AI 私人厨师</h1>
                        </div>
                    </div>
                    <button type="button" onClick={handleNewChat} className="ghost-button">
                        <Plus size={15}/>
                        <span>新的一餐</span>
                    </button>
                </div>
            </header>

            <main className="mx-auto flex min-h-screen max-w-3xl flex-col px-5 pt-24 pb-44">
                {messages.length === 0 ? (
                    <section className="empty-state">
                        <div className="note-card" aria-hidden="true">
                            <Camera size={26} strokeWidth={1.5}/>
                            <span>食材照片</span>
                        </div>
                        <p className="eyebrow">今天吃什么</p>
                        <h2 className="hero-title">拍张照片，<br/>冰箱替你说话。</h2>
                        <p className="hero-copy">
                            上传食材照片，或直接说说手边有什么。我会给你一份今晚就能开做的家常菜谱。
                        </p>
                        <div className="step-list">
                            <div className="step-item">
                                <span className="step-number">01</span>
                                <p>拍下食材</p>
                            </div>
                            <div className="step-item">
                                <span className="step-number">02</span>
                                <p>说说口味</p>
                            </div>
                            <div className="step-item">
                                <span className="step-number">03</span>
                                <p>开火做饭</p>
                            </div>
                        </div>
                    </section>
                ) : (
                    <section className="message-list">
                        <div className="conversation-label">
                            <span>这一餐</span>
                        </div>
                        {messages.map((message) => (
                            <ChatMessage key={message.id} message={message}/>
                        ))}
                        <div ref={messagesEndRef}/>
                    </section>
                )}
            </main>

            <div className="composer-dock">
                <div className="composer-inner">
                    <ChatInput
                        onSend={handleSend}
                        disabled={processing}
                        selectedModel={selectedModel}
                        onModelChange={setSelectedModel}
                    />
                </div>
            </div>
        </div>
    );
}
