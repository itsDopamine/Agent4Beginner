import type {ProcessSource} from "@/types/chat";
import {SourceItem} from "@/components/chat/SourceItem";
import styles from "./SourceList.module.css";
import {cx} from "@/utils/classes";

interface SourceListProps {
    sources: ProcessSource[];
    variant?: "popover";
}

export function SourceList({sources, variant}: SourceListProps) {
    return (
        <ul className={cx(styles, "source-list", variant === "popover" && "source-list--popover")}>
            {sources.map((source, index) => (
                <SourceItem
                    key={`${source.source}-${source.location ?? ""}-${source.url ?? ""}-${source.page ?? ""}-${index}`}
                    source={source}
                />
            ))}
        </ul>
    );
}
