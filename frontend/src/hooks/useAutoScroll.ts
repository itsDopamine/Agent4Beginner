"use client";

/**
 * 通用虚拟滚动 + 末尾锚定（基于 TanStack Virtual 官方 chat 示例）。
 * 与业务解耦：不认识 Message、不判断 role、不关心 threadId；由调用方提供
 * getItemKey 取稳定 key、anchorKey 作为"强制贴底"触发键。
 *
 * 跟随语义：
 * - anchorTo:'end' + scrollEndThreshold：只有停在底部附近才算 pinned；
 * - followOnAppend：pinned 时末尾追加（流式增长）自动跟随，上滚后暂停；
 * - anchorKey 变化（如发新消息/切换会话）时强制贴底，直到用户主动上滚；
 * - measureElement 动态测量每条真实高度。
 */

/* eslint-disable react-hooks/incompatible-library -- virtualizer 的 ref/方法需在 render 期读取 */
import {useCallback, useLayoutEffect, useRef, useState} from "react";
import {useVirtualizer} from "@tanstack/react-virtual";

const ESTIMATED_ROW_HEIGHT = 120;
const SCROLL_END_THRESHOLD = 80;
const OVERSCAN = 6;

export interface UseAutoScrollOptions<T> {
    getItemKey: (item: T, index: number) => string;
    // 变化时强制贴底：调用方用"最后一条关键项 id + 会话 id"等业务键传入
    anchorKey: string;
}

export function useAutoScroll<T>(items: T[], {getItemKey, anchorKey}: UseAutoScrollOptions<T>) {
    const scrollRef = useRef<HTMLDivElement>(null);
    const [pinned, setPinned] = useState(true);
    const stickRef = useRef(true);
    const lastScrollTopRef = useRef(0);

    const keyOf = useCallback(
        (index: number) => getItemKey(items[index], index),
        [getItemKey, items]
    );

    const virtualizer = useVirtualizer({
        count: items.length,
        getScrollElement: () => scrollRef.current,
        estimateSize: () => ESTIMATED_ROW_HEIGHT,
        getItemKey: keyOf,
        anchorTo: "end",
        followOnAppend: true,
        scrollEndThreshold: SCROLL_END_THRESHOLD,
        overscan: OVERSCAN,
        directDomUpdates: true,
        onChange: (instance) => {
            if (stickRef.current && !instance.isAtEnd()) {
                instance.scrollToEnd();
            }
            setPinned(stickRef.current || instance.isAtEnd());
        },
    });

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

    useLayoutEffect(() => {
        stickRef.current = true;
        virtualizer.scrollToEnd();
    }, [anchorKey, virtualizer]);

    const resetFollow = useCallback(() => {
        stickRef.current = true;
        virtualizer.scrollToEnd();
    }, [virtualizer]);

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
