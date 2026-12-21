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
