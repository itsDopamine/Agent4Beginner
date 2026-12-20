/**
 * 正文引用解析：模型在回答里用 [n] 标注引用来源，前端据此只渲染被引用的来源。
 * 与后端 shared/capabilities/citations.py 共用同一编号体系（ref 即正文里的 n）。
 */
import type {Message, ProcessSource} from "@/types/chat";

// 只匹配纯数字方括号，避免误伤 Markdown 链接 [text](url) 或普通方括号文本。
const CITATION_PATTERN = /\[(\d+)\]/g;

/** 提取正文里出现过的引用编号，按首次出现顺序去重。 */
export function parseCitedRefs(content: string): Set<number> {
    const refs = new Set<number>();
    if (!content) return refs;
    const re = new RegExp(CITATION_PATTERN.source, "g");
    let match: RegExpExecArray | null;
    while ((match = re.exec(content)) !== null) {
        refs.add(Number(match[1]));
    }
    return refs;
}

/**
 * 汇总"被正文 [n] 引用"的来源，供回答下方的参考来源区展示。
 * - 以 ref 为唯一键去重，ref 与正文编号一致；
 * - 只保留正文真正引用过的编号，没有引用则不展示任何来源；
 * - 无 ref 的旧数据不进引用区（过程面板仍可展示工具候选来源）。
 * 返回顺序与正文引用首次出现顺序一致。
 */
export function collectCitedSources(message: Message): ProcessSource[] {
    if (!message.steps || !message.content) return [];
    const cited = parseCitedRefs(message.content);
    if (cited.size === 0) return [];
    const byRef = new Map<number, ProcessSource>();
    for (const step of message.steps) {
        for (const source of step.sources ?? []) {
            if (typeof source.ref !== "number" || source.ref <= 0) continue;
            if (!cited.has(source.ref)) continue;
            if (!byRef.has(source.ref)) byRef.set(source.ref, source);
        }
    }
    return [...cited]
        .filter((ref) => byRef.has(ref))
        .map((ref) => byRef.get(ref)!);
}
