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
    // 按 ref 升序展示，避免正文里【9】【7】【10】的先后让来源区看起来是乱序。
    return [...cited]
        .filter((ref) => byRef.has(ref))
        .sort((a, b) => a - b)
        .map((ref) => byRef.get(ref)!);
}

/** mdast 节点的最小形状：只递归 children，不碰 code/link 内部文本。 */
interface MdastNode {
    type: string;
    value?: string;
    url?: string;
    children?: MdastNode[];
}

const SKIP_TYPES = new Set(["code", "inlineCode", "link", "linkReference", "definition"]);

function splitCitationText(node: MdastNode): MdastNode[] {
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
        result.push({
            type: "link",
            url: `#source-${ref}`,
            children: [{type: "text", value: String(ref)}],
        });
        last = match.index + match[0].length;
    }
    if (last < value.length) {
        result.push({type: "text", value: value.slice(last)});
    }
    return result;
}

function transformChildren(children: MdastNode[]): MdastNode[] {
    const result: MdastNode[] = [];
    for (const node of children) {
        if (node.type === "text" && typeof node.value === "string") {
            result.push(...splitCitationText(node));
            continue;
        }
        if (node.children && !SKIP_TYPES.has(node.type)) {
            node.children = transformChildren(node.children);
        }
        result.push(node);
    }
    return result;
}

/**
 * remark 插件：把正文里的 [n] / 【n】转成指向来源卡片的锚点链接。
 * 渲染层据此把裸标记变成可识别、可点击的引用徽标；代码块与已有链接内的文本不动。
 */
export function remarkCitations() {
    return (tree: Root) => {
        tree.children = transformChildren(tree.children as MdastNode[]) as Root["children"];
    };
}
