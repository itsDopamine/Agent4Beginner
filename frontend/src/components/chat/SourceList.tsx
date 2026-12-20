import type {ProcessSource} from "@/types/chat";
import {SourceItem} from "@/components/chat/SourceItem";
import styles from "./SourceList.module.css";
import {cx} from "@/utils/classes";

interface SourceListProps {
    sources: ProcessSource[];
    variant?: "popover" | "strip";
}

export function SourceList({sources, variant}: SourceListProps) {
    return (
        <ul className={cx(styles, "source-list", variant === "popover" && "source-list--popover", variant === "strip" && "source-list--strip")}>
            {sources.map((source, index) => (
                <SourceItem
                    key={`${source.ref ?? "x"}-${source.source}-${source.location ?? ""}-${source.url ?? ""}-${source.page ?? ""}-${index}`}
                    source={source}
                    // strip 徽标用 ref 与正文 [n] 对齐；旧数据无 ref 时回退到位置序号。
                    index={
                        variant === "strip"
                            ? source.ref ?? index + 1
                            : undefined
                    }
                />
            ))}
        </ul>
    );
}
