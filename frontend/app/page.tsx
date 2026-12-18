"use client";

import {useEffect, useRef} from "react";
import {Camera, ChefHat, Compass, Plus} from "lucide-react";
import {ChatMessage} from "@/components/ChatMessage";
import {ChatInput} from "@/components/ChatInput";
import {useChat} from "@/hooks/useChat";
import {AGENT_ORDER} from "@/lib/agents";

export default function Home() {
    const {
        activeAgent,
        setActiveAgent,
        agents,
        messages,
        processing,
        selectedModel,
        setSelectedModel,
        handleSend,
        handleNewChat,
    } = useChat();

    const config = agents[activeAgent];
    const messagesEndRef = useRef<HTMLDivElement>(null);

    // 滚动到底部
    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({behavior: "smooth"});
    }, [messages, activeAgent]);

    return (
        <div className={`min-h-screen text-ink ${config.themeClass}`}>
            <header className="site-header">
                <div className="header-inner">
                    <div className="flex items-center gap-3">
                        <div className="brand-mark">
                            {activeAgent === "chef" ? (
                                <ChefHat size={20} strokeWidth={1.8}/>
                            ) : (
                                <Compass size={20} strokeWidth={1.8}/>
                            )}
                        </div>
                        <div>
                            <p className="eyebrow">{config.eyebrow}</p>
                            <h1 className="display-title">{config.name}</h1>
                        </div>
                    </div>
                    <button type="button" onClick={() => handleNewChat(activeAgent)} className="ghost-button">
                        <Plus size={15}/>
                        <span>{config.newChatLabel}</span>
                    </button>
                </div>
            </header>

            <main className="mx-auto flex min-h-screen max-w-3xl flex-col px-5 pt-24 pb-44">
                {/* Agent 切换器 */}
                <nav className="agent-switcher" aria-label="切换 Agent">
                    {AGENT_ORDER.map((key) => {
                        const item = agents[key];
                        const active = key === activeAgent;
                        return (
                            <button
                                key={key}
                                type="button"
                                className={`agent-switch ${active ? "is-active" : ""}`}
                                onClick={() => setActiveAgent(key)}
                                aria-pressed={active}
                            >
                                {key === "chef" ? (
                                    <ChefHat size={15} strokeWidth={1.8}/>
                                ) : (
                                    <Compass size={15} strokeWidth={1.8}/>
                                )}
                                <span>{item.name}</span>
                            </button>
                        );
                    })}
                </nav>

                {messages.length === 0 ? (
                    <section className="empty-state">
                        <div className="note-card" aria-hidden="true">
                            {config.emptyIcon === "camera" ? (
                                <Camera size={26} strokeWidth={1.5}/>
                            ) : (
                                <Compass size={26} strokeWidth={1.5}/>
                            )}
                            <span>{config.emptyNote}</span>
                        </div>
                        <h2 className="hero-title">{config.emptyTitle}</h2>
                        <p className="hero-copy">{config.emptyCopy}</p>
                        <ol className="step-list">
                            {config.steps.map((step, index) => (
                                <li key={step} className="step-item">
                                    <span className="step-number">{index + 1}</span>
                                    <p>{step}</p>
                                </li>
                            ))}
                        </ol>
                    </section>
                ) : (
                    <div className="message-list">
                        <div className="conversation-label">{config.conversationLabel}</div>
                        {messages.map((message) => (
                            <ChatMessage
                                key={message.id}
                                message={message}
                                assistantIcon={activeAgent === "chef" ? "chef" : "compass"}
                                typingLabel={config.typingLabel}
                                imageAlt={activeAgent === "chef" ? "食材照片" : "参考资料图片"}
                            />
                        ))}
                        <div ref={messagesEndRef}/>
                    </div>
                )}
            </main>

            <div className="composer-dock">
                <div className="composer-inner">
                    <ChatInput
                        key={activeAgent}
                        onSend={(text, file) => handleSend(activeAgent, text, file)}
                        selectedModel={selectedModel}
                        onModelChange={(model) => setSelectedModel(activeAgent, model)}
                        disabled={processing}
                        agent={activeAgent}
                        placeholder={config.placeholder}
                        uploadLabel={config.uploadLabel}
                    />
                </div>
            </div>
        </div>
    );
}
