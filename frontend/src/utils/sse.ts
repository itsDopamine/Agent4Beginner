/**
 * SSE 帧解析辅助
 */

export function asRecord(value: unknown): Record<string, unknown> {
    return value && typeof value === "object" && !Array.isArray(value)
        ? (value as Record<string, unknown>)
        : {};
}

export function parseSseFrame(
    frame: string
): {event: string; data: Record<string, unknown>} | null {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of frame.split(/\r?\n/)) {
        if (!line || line.startsWith(":")) continue;
        if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trimStart());
        }
    }
    if (dataLines.length === 0) return null;
    try {
        return {event: eventName, data: asRecord(JSON.parse(dataLines.join("\n")))};
    } catch {
        return null;
    }
}
