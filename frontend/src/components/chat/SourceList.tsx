import type {ProcessSource} from "@/types/chat";
import {SourceItem} from "@/components/chat/SourceItem";
import styles from "./SourceList.module.css";
import {cx} from "@/utils/classes";

interface SourceListProps {
    sources: ProcessSource[];
    variant?: "popover" | "strip";
    // ref → 展示序号：strip 用它把正文引用的 ref 重编为连续序号，避免跳号。
    displayMap?: Map<number, number>;
}

export function SourceList({sources, variant, displayMap}: SourceListProps) {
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
                    />
                );
            })}
        </ul>
    );
}
