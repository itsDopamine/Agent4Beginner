/**
 * 正文引用解析：模型在回答里用 [n] 标注引用来源，前端据此只渲染被引用的来源。
 * 与后端 shared/capabilities/citations.py 共用同一编号体系（ref 即正文里的 n）。
 */
import type {Root} from "mdast";
import type {Message, ProcessSource} from "@/types/chat";

// 兼容半角 [1] 与全角【1】：中文模型常按语境输出全角，只认半角会让来源区永远为空。
// 只匹配纯数字方括号，避免误伤 Markdown 链接 [text](url) 或普通方括号文本；
// 与后端 shared/capabilities/citations.py 保持同一规则。
const CITATION_PATTERN = /\[(\d+)\]|【(\d+)】/g;

/** 提取正文里出现过的引用编号，按首次出现顺序去重。 */
export function parseCitedRefs(content: string): Set<number> {
    const refs = new Set<number>();
    if (!content) return refs;
    const re = new RegExp(CITATION_PATTERN.source, "g");
    let match: RegExpExecArray | null;
    while ((match = re.exec(content)) !== null) {
        const value = match[1] ?? match[2];
        if (value) refs.add(Number(value));
    }
    return refs;
}

/** 正文里被引用、且能在步骤来源里找到的 ref，按正文首次出现顺序去重。 */
function citedRefsInOrder(message: Message): number[] {
    if (!message.steps || !message.content) return [];
    const cited = parseCitedRefs(message.content);
    if (cited.size === 0) return [];
    const available = new Set<number>();
    for (const step of message.steps) {
        for (const source of step.sources ?? []) {
            if (typeof source.ref === "number" && source.ref > 0) available.add(source.ref);
        }
    }
    // parseCitedRefs 用 Set 保序，这里按正文出现顺序过滤出实际可展示的 ref。
    return [...cited].filter((ref) => available.has(ref));
}

/**
 * 汇总"被正文 [n] 引用"的来源，供回答下方的参考来源区展示。
 * - 以 ref 为唯一键去重，只保留正文真正引用过的来源；
 * - 无 ref 的旧数据不进引用区（过程面板仍可展示工具候选来源）。
 * 返回顺序与正文引用首次出现顺序一致，供展示序号按此顺序重编。
 */
export function collectCitedSources(message: Message): ProcessSource[] {
    const refs = citedRefsInOrder(message);
    if (refs.length === 0) return [];
    const byRef = new Map<number, ProcessSource>();
    for (const step of message.steps ?? []) {
        for (const source of step.sources ?? []) {
            if (typeof source.ref !== "number" || source.ref <= 0) continue;
            if (!byRef.has(source.ref)) byRef.set(source.ref, source);
        }
    }
    return refs.map((ref) => byRef.get(ref)!).filter((s): s is ProcessSource => Boolean(s));
}

/**
 * ref → 展示序号：按正文引用顺序重编为 1..N，避免跳号。
 * 正文徽标与来源卡片共用这张表，序号连续但内部仍以 ref 关联。
 */
export function buildCitationDisplayMap(message: Message): Map<number, number> {
    const map = new Map<number, number>();
    citedRefsInOrder(message).forEach((ref, index) => map.set(ref, index + 1));
    return map;
}

/** mdast 节点的最小形状：只递归 children，不碰 code/link 内部文本。 */
interface MdastNode {
    type: string;
    value?: string;
    url?: string;
    children?: MdastNode[];
}

const SKIP_TYPES = new Set(["code", "inlineCode", "link", "linkReference", "definition"]);

/**
 * 来源锚点 id：带上消息 id 保证同一会话多条消息各自唯一，
 * 否则多个回答都从 source-1 开始，点击引用只会跳到第一条消息的卡片。
 */
export function sourceAnchorId(messageId: string, display: number): string {
    const safeId = (messageId || "msg").replace(/[^A-Za-z0-9_-]/g, "_");
    return `source-${safeId}-${display}`;
}

function splitCitationText(node: MdastNode, displayMap: Map<number, number>, anchorPrefix: string): MdastNode[] {
    const value = node.value ?? "";
    const result: MdastNode[] = [];
    const re = new RegExp(CITATION_PATTERN.source, "g");
    let last = 0;
    let match: RegExpExecArray | null;
    while ((match = re.exec(value)) !== null) {
        if (match.index > last) {
            result.push({type: "text", value: value.slice(last, match.index)});
        }
        const ref = Number(match[1] ?? match[2]);
        const display = displayMap.get(ref);
        if (display === undefined) {
            // 模型引用了不存在的编号（或来源未收集到）：保留原文，不生成死链。
            result.push({type: "text", value: match[0]});
        } else {
            result.push({
                type: "link",
                url: `#${sourceAnchorId(anchorPrefix, display)}`,
                children: [{type: "text", value: String(display)}],
            });
        }
        last = match.index + match[0].length;
    }
    if (last < value.length) {
        result.push({type: "text", value: value.slice(last)});
    }
    return result;
}

function transformChildren(children: MdastNode[], displayMap: Map<number, number>, anchorPrefix: string): MdastNode[] {
    const result: MdastNode[] = [];
    for (const node of children) {
        if (node.type === "text" && typeof node.value === "string") {
            result.push(...splitCitationText(node, displayMap, anchorPrefix));
            continue;
        }
        if (node.children && !SKIP_TYPES.has(node.type)) {
            node.children = transformChildren(node.children, displayMap, anchorPrefix);
        }
        result.push(node);
    }
    return result;
}

/**
 * remark 插件：把正文里的 [n] / 【n】转成指向来源卡片的锚点链接。
 * 展示序号按正文引用顺序重编（displayMap），与来源卡片序号一致，避免跳号；
 * 代码块与已有链接内的文本不动。
 */
export function remarkCitations(displayMap: Map<number, number>, anchorPrefix: string) {
    return (tree: Root) => {
        tree.children = transformChildren(
            tree.children as MdastNode[], displayMap, anchorPrefix
        ) as Root["children"];
    };
}
