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

// 引用徽标 title 前缀：a 组件据此在 hast node.properties.title 上识别徽标，
// 避免依赖未被 Streamdown 透传的 className。以私有区字符开头，避免与普通链接撞车。
export const CITATION_TITLE_PREFIX = "\uE000citation\uE000";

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

/** 引用解析所需的最小消息形状：定稿消息与流式节流快照都能传入。 */
type CitationSource = Pick<Message, "content" | "steps">;

/** 正文里被引用、且能在步骤来源里找到的 ref，按正文首次出现顺序去重。 */
function citedRefsInOrder(message: CitationSource): number[] {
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
export function buildCitationDisplayMap(message: CitationSource): Map<number, number> {
    const map = new Map<number, number>();
    citedRefsInOrder(message).forEach((ref, index) => map.set(ref, index + 1));
    return map;
}

/**
 * 正文引用徽标的跳转信息：ref → 展示序号 + 外链 + hover 提示。
 * 有 url 的来源（web_search）徽标直接跳外链；无 url 的本地资料库来源只做提示，
 * 不生成锚点——正文不再依赖来源卡片在 DOM 中存在，这是虚拟滚动的前提。
 */
export interface CitationLink {
    display: number;
    href?: string;
    title: string;
}

/**
 * 搜索摘要纯文本化兜底：剥离混入的 Markdown 图片/链接语法、裸 URL 与控制字符。
 * 后端入库时已清洗一次（shared/text.py 同一套规则），这里再兜底一层，供来源卡片
 * 与正文引用徽标 hover 共用，避免两处重复实现。
 */
export function cleanSnippet(raw: string): string {
    let text = raw;
    text = text.replace(/!\[[^\]]*\]\([^)]*\)/g, " ");
    text = text.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");
    text = text.replace(/!\[[^\]]*\([^)\s]*/g, " ");
    let previous: string;
    do {
        previous = text;
        text = text.replace(/\]\([^)\s]*/g, " ").replace(/!\[/g, " ");
    } while (text !== previous);
    text = text.replace(/https?:\/\/[^\s<>"'，。；）】]+/g, " ");
    text = text.replace(/[\[\]!()<>]/g, " ").replace(/[\u0000-\u001f\u007f]/g, " ");
    return text.replace(/\s+/g, " ").trim();
}

// 引用徽标 hover 摘要的最大长度，避免长 snippet 撑爆 title 提示。
const CITATION_TITLE_SNIPPET_CHARS = 80;

function citationTitle(source: ProcessSource): string {
    const parts = [source.source];
    const snippet = source.snippet ? cleanSnippet(source.snippet) : "";
    if (snippet) {
        parts.push(
            snippet.length > CITATION_TITLE_SNIPPET_CHARS
                ? `${snippet.slice(0, CITATION_TITLE_SNIPPET_CHARS)}…`
                : snippet
        );
    }
    if (typeof source.page === "number" && source.page > 0) parts.push(`第 ${source.page} 页`);
    return parts.join(" · ");
}

/** 按正文引用顺序构建 ref → 外链信息，供 remark 插件生成引用徽标。 */
export function buildCitationLinks(message: CitationSource): Map<number, CitationLink> {
    const sources = collectCitedSources(message as Message);
    const map = new Map<number, CitationLink>();
    sources.forEach((source, index) => {
        if (typeof source.ref !== "number") return;
        map.set(source.ref, {
            display: index + 1,
            href: source.url,
            title: citationTitle(source),
        });
    });
    return map;
}

/** mdast 节点的最小形状：只递归 children，不碰 code/link 内部文本。 */
interface MdastNode {
    type: string;
    value?: string;
    url?: string;
    data?: {hProperties?: Record<string, string>};
    children?: MdastNode[];
}

const SKIP_TYPES = new Set(["code", "inlineCode", "link", "linkReference", "definition"]);

function splitCitationText(node: MdastNode, links: Map<number, CitationLink>): MdastNode[] {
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
        const link = links.get(ref);
        if (!link) {
            // 模型引用了不存在的编号（或来源未收集到）：保留原文，不生成死链。
            result.push({type: "text", value: match[0]});
        } else {
            // 有外链跳原文；无外链（本地资料库来源）由 a 组件渲染成不可点击徽标。
            // title 用固定前缀标记引用徽标：Streamdown 不把 hProperties 展开到顶层 props，
            // 但 hast node.properties.title 可靠透传，a 组件据此识别（className 不可靠）。
            const plain = !link.href;
            result.push({
                type: "link",
                url: link.href ?? "#",
                data: {
                    hProperties: {
                        title: `${CITATION_TITLE_PREFIX}${plain ? "plain|" : "link|"}${link.title}`,
                    },
                },
                children: [{type: "text", value: String(link.display)}],
            });
        }
        last = match.index + match[0].length;
    }
    if (last < value.length) {
        result.push({type: "text", value: value.slice(last)});
    }
    return result;
}

function transformChildren(children: MdastNode[], links: Map<number, CitationLink>): MdastNode[] {
    const result: MdastNode[] = [];
    for (const node of children) {
        if (node.type === "text" && typeof node.value === "string") {
            result.push(...splitCitationText(node, links));
            continue;
        }
        if (node.children && !SKIP_TYPES.has(node.type)) {
            node.children = transformChildren(node.children, links);
        }
        result.push(node);
    }
    return result;
}

/**
 * remark 插件：把正文里的 [n] / 【n】转成引用徽标。
 * 有外链跳原文、无外链则 hover 显示来源信息；都不再依赖来源卡片在 DOM 中存在，
 * 因此消息列表可虚拟化。展示序号按正文引用顺序重编（links），与卡片序号一致。
 * 代码块与已有链接内的文本不动。
 */
export function remarkCitations(links: Map<number, CitationLink>) {
    return (tree: Root) => {
        tree.children = transformChildren(
            tree.children as MdastNode[], links
        ) as Root["children"];
    };
}
