import type {ProcessSource} from "@/types/chat";
import {SourceItem} from "@/components/chat/SourceItem";
import {sourceAnchorId} from "@/utils/citations";
import styles from "./SourceList.module.css";
import {cx} from "@/utils/classes";

interface SourceListProps {
    sources: ProcessSource[];
    variant?: "popover" | "strip";
    // ref → 展示序号：strip 用它把正文引用的 ref 重编为连续序号，避免跳号。
    displayMap?: Map<number, number>;
    // 消息 id：拼进锚点，保证多条消息的来源卡片 id 不冲突。
    anchorPrefix?: string;
}

export function SourceList({sources, variant, displayMap, anchorPrefix}: SourceListProps) {
    return (
        <ul className={cx(styles, "source-list", variant === "popover" && "source-list--popover", variant === "strip" && "source-list--strip")}>
            {sources.map((source, index) => {
                // 展示序号：优先按正文引用顺序重编，旧数据无映射时回退位置序号。
                const display = source.ref !== undefined && displayMap?.has(source.ref)
                    ? displayMap.get(source.ref)!
                    : index + 1;
                return (
                    <SourceItem
                        key={`${source.ref ?? "x"}-${source.source}-${source.location ?? ""}-${source.url ?? ""}-${source.page ?? ""}-${index}`}
                        source={source}
                        index={variant === "strip" ? display : undefined}
                        anchorId={variant === "strip" && anchorPrefix
                            ? sourceAnchorId(anchorPrefix, display)
                            : undefined}
                    />
                );
            })}
        </ul>
    );
}
