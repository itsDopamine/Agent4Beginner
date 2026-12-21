"use client";

/**
 * 聊天滚动跟随：基于 TanStack Virtual 的虚拟滚动 + 官方 chat 示例的末尾锚定模型。
 *
 * 为什么虚拟化：正文 [n] 引用已改为外链，不再依赖来源卡片在 DOM 中存在
 * （见 utils/citations.ts），解除了虚拟滚动的结构性障碍；消息量级无上限，
 * 虚拟列表避免长会话里成百上千条消息同时挂 DOM。
 *
 * 跟随语义（与 assistant-ui / 官方 chat 示例一致）：
 * - anchorTo:'end' + scrollEndThreshold：只有停在底部附近才算 pinned；
 * - followOnAppend：pinned 时末尾追加（流式增长）自动跟随，上滚后暂停；
 * - 用户发新消息、切换会话、加载历史后：stickRef 强制贴底，直到用户主动上滚；
 * - measureElement：动态测量每条消息真实高度（Streamdown 分块渲染会撑高）。
 *
 * 历史加载是「替换数组」而非 append，followOnAppend 不覆盖；且行高在首次
 * scrollToEnd 之后才被 measureElement 测出、容器继续撑高。故用 stickRef + onChange
 * 在测量撑高期间补贴底，用户主动上滚（movingUp）才解除——与官方示例的滚动手势判定一致。
 */
import {useCallback, useLayoutEffect, useRef, useState} from "react";
import {useVirtualizer} from "@tanstack/react-virtual";
import type {Message} from "@/types/chat";

const ESTIMATED_ROW_HEIGHT = 120;
const SCROLL_END_THRESHOLD = 80;
const OVERSCAN = 6;

export function useChatAutoScroll(messages: Message[], threadId: string) {
    const scrollRef = useRef<HTMLDivElement>(null);
    const [pinned, setPinned] = useState(true);
    // 强制跟随：历史加载/会话切换/发消息后置 true；用户主动上滚才置 false。
    const stickRef = useRef(true);
    const lastScrollTopRef = useRef(0);

    // getItemKey 必须稳定按消息 id 取值：切换会话前置/替换数据时，virtualizer 能
    // 按 key 识别同一条消息，配合 anchorTo:'end' 保持视觉位置不跳。
    const getItemKey = useCallback(
        (index: number) => messages[index]?.id ?? index,
        [messages]
    );

    // TanStack Virtual 返回的 ref/方法需在 render 期访问，React Compiler 无法安全记忆化；
    // 已按官方 chat 示例启用 directDomUpdates，此处仅抑制该库的兼容性诊断。
    // eslint-disable-next-line react-hooks/incompatible-library
    const virtualizer = useVirtualizer({
        count: messages.length,
        getScrollElement: () => scrollRef.current,
        estimateSize: () => ESTIMATED_ROW_HEIGHT,
        getItemKey,
        anchorTo: "end",
        followOnAppend: true,
        scrollEndThreshold: SCROLL_END_THRESHOLD,
        overscan: OVERSCAN,
        directDomUpdates: true,
        // 测量撑高、内容追加都会触发 onChange。强制跟随期间若尚未到末尾就补贴底，
        // 覆盖「历史加载后首屏测量未完成」这一 followOnAppend 不管的场景。
        onChange: (instance) => {
            if (stickRef.current && !instance.isAtEnd()) {
                instance.scrollToEnd();
            }
            setPinned(stickRef.current || instance.isAtEnd());
        },
    });

    // 用户滚动手势：只有主动向上滚动才解除强制跟随；回到底部附近恢复跟随。
    // 程序化的 scrollToEnd/测量撑高只会让 scrollTop 增大，不会被误判为上滚。
    const onScroll = useCallback(() => {
        const element = scrollRef.current;
        if (!element) return;
        const top = element.scrollTop;
        const movingUp = top < lastScrollTopRef.current - 1;
        lastScrollTopRef.current = top;
        if (movingUp) {
            stickRef.current = false;
            setPinned(false);
        } else if (element.scrollHeight - top - element.clientHeight <= SCROLL_END_THRESHOLD) {
            stickRef.current = true;
            setPinned(true);
        }
    }, []);

    // 发新消息/切换会话后无条件贴底：以最后一条 user 消息 id + 会话 id 为触发条件。
    // 切换会话时 lastUserId 可能相同（都是新会话的首条），故并入 threadId。
    const lastUserMessageId = messages.reduce<string>(
        (acc, message) => (message.role === "user" ? message.id : acc),
        ""
    );
    useLayoutEffect(() => {
        stickRef.current = true;
        virtualizer.scrollToEnd();
    }, [lastUserMessageId, threadId, virtualizer]);

    // 发送/切换会话时即时贴底（新消息到达前的主动复位）。
    const resetFollow = useCallback(() => {
        stickRef.current = true;
        virtualizer.scrollToEnd();
    }, [virtualizer]);

    // 「回到最新」按钮：平滑滚动到最新并恢复跟随。
    const scrollToLatest = useCallback(() => {
        stickRef.current = true;
        virtualizer.scrollToEnd({behavior: "smooth"});
    }, [virtualizer]);

    return {
        scrollRef,
        virtualizer,
        pinned,
        onScroll,
        resetFollow,
        scrollToLatest,
    };
}
