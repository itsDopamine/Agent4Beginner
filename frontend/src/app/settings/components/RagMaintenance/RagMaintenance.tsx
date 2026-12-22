"use client";

/**
 * 考据知识库维护入口：默认由构建期环境变量隐藏。
 * 开启后复用后端 RagUpdateService，支持全量/增量、试运行与连接重载。
 */
import {useCallback, useEffect, useState} from "react";
import {Database, Loader2, RefreshCw} from "lucide-react";
import {
    getRagStatus,
    reloadRag,
    updateRag,
    type RagStatus,
    type RagUpdateResult,
} from "@/services/rag";
import {toReadableError} from "@/services/http";
import styles from "./RagMaintenance.module.css";

function parseIds(raw: string): string[] {
    return raw
        .split(/[,，\n]/)
        .map((item) => item.trim())
        .filter(Boolean);
}

export function RagMaintenance({
    ragId = "genshin",
    ragIds,
}: {
    ragId?: string;
    ragIds?: string[];
}) {
    const choices = ragIds && ragIds.length > 1 ? ragIds : [ragId];
    const [activeRagId, setActiveRagId] = useState(choices.includes(ragId) ? ragId : choices[0]);
    const [status, setStatus] = useState<RagStatus | null>(null);
    const [mode, setMode] = useState<"incremental" | "full">("incremental");
    const [dryRun, setDryRun] = useState(true);
    const [force, setForce] = useState(false);
    const [collection, setCollection] = useState("");
    const [onlyIds, setOnlyIds] = useState("");
    const [result, setResult] = useState<RagUpdateResult | null>(null);
    const [error, setError] = useState("");
    const [statusBusy, setStatusBusy] = useState(false);
    const [updateBusy, setUpdateBusy] = useState(false);
    const [reloadBusy, setReloadBusy] = useState(false);

    const refreshStatus = useCallback(async () => {
        setStatusBusy(true);
        try {
            setStatus(await getRagStatus(activeRagId));
            setError("");
        } catch (caught) {
            setError(toReadableError(caught, "读取知识库状态失败").message);
        } finally {
            setStatusBusy(false);
        }
    }, [activeRagId]);

    useEffect(() => {
        void refreshStatus();
    }, [refreshStatus]);

    const onUpdate = async () => {
        setUpdateBusy(true);
        setError("");
        try {
            setResult(await updateRag({
                mode,
                dry_run: dryRun,
                force,
                only_ids: parseIds(onlyIds),
                collection: collection.trim() || undefined,
            }, activeRagId));
            if (!dryRun) await refreshStatus();
        } catch (caught) {
            setError(toReadableError(caught, "知识库更新失败").message);
        } finally {
            setUpdateBusy(false);
        }
    };

    const onReload = async () => {
        setReloadBusy(true);
        setError("");
        try {
            setStatus(await reloadRag(activeRagId));
        } catch (caught) {
            setError(toReadableError(caught, "重载知识库连接失败").message);
        } finally {
            setReloadBusy(false);
        }
    };

    const busy = statusBusy || updateBusy || reloadBusy;

    return (
        <section className={styles.rag}>
            <div className={styles.rag__head}>
                <span className={styles.rag__icon}><Database size={17}/></span>
                <div>
                    <h2 className={styles.rag__title}>
                        {activeRagId === "genshin" ? "考据知识库维护" : `知识库维护（${activeRagId}）`}
                    </h2>
                    <p className={styles.rag__subtitle}>可试运行，也可切换全量/增量更新</p>
                </div>
                <button
                    type="button"
                    className={styles.rag__iconBtn}
                    onClick={() => void refreshStatus()}
                    disabled={busy}
                    aria-label="刷新知识库状态"
                    title="刷新状态"
                >
                    <RefreshCw size={15} className={statusBusy ? styles.rag__spin : ""}/>
                </button>
            </div>

            {status && (
                <dl className={styles.rag__stats}>
                    <div><dt>活跃 collection</dt><dd>{status.active_collection ?? status.collection}</dd></div>
                    <div><dt>向量条数</dt><dd>{status.count}</dd></div>
                    <div><dt>schema</dt><dd>v{status.schema_version}</dd></div>
                    <div><dt>素材数</dt><dd>{status.sources.length}</dd></div>
                </dl>
            )}
            {status?.error && <p className={styles.rag__hint}>状态提示：{status.error}</p>}

            <div className={styles.rag__form}>
                {choices.length > 1 && (
                    <label className={styles.rag__field}>
                        <span>目标知识库</span>
                        <select
                            value={activeRagId}
                            onChange={(event) => {
                                setActiveRagId(event.target.value);
                                setResult(null);
                                setError("");
                            }}
                        >
                            {choices.map((id) => <option key={id} value={id}>{id}</option>)}
                        </select>
                    </label>
                )}
                <label className={styles.rag__field}>
                    <span>更新模式</span>
                    <select value={mode} onChange={(event) => setMode(event.target.value as "incremental" | "full")}>
                        <option value="incremental">增量更新（按指纹）</option>
                        <option value="full">全量重建（可蓝绿切换）</option>
                    </select>
                </label>
                <label className={styles.rag__field}>
                    <span>目标 collection（可选）</span>
                    <input
                        value={collection}
                        onChange={(event) => setCollection(event.target.value)}
                        placeholder="留空使用当前活跃 collection"
                        maxLength={64}
                    />
                </label>
                <label className={styles.rag__field}>
                    <span>仅更新素材 id（可选，逗号分隔）</span>
                    <input
                        value={onlyIds}
                        onChange={(event) => setOnlyIds(event.target.value)}
                        placeholder="如 3.png,世界设定.txt"
                    />
                </label>
                <div className={styles.rag__checks}>
                    <label><input type="checkbox" checked={dryRun} onChange={(event) => setDryRun(event.target.checked)}/>试运行</label>
                    <label><input type="checkbox" checked={force} onChange={(event) => setForce(event.target.checked)}/>强制重解析</label>
                </div>
                <div className={styles.rag__actions}>
                    <button type="button" className={styles.rag__primary} onClick={() => void onUpdate()} disabled={busy}>
                        {updateBusy && <Loader2 size={14} className={styles.rag__spin}/>}
                        {dryRun ? "试运行" : "开始更新"}
                    </button>
                    <button type="button" className={styles.rag__secondary} onClick={() => void onReload()} disabled={busy}>
                        重载连接
                    </button>
                </div>
            </div>

            {result && (
                <div className={styles.rag__result}>
                    <strong>{result.dry_run ? "试运行计划" : "更新结果"}</strong>
                    <p>
                        新增 {result.added} · 更新 {result.updated} · 未变 {result.unchanged} ·
                        删除来源 {result.removed} · 写入 {result.written} · 清理 {result.deleted}
                    </p>
                    {result.notes?.map((note) => <p key={note}>{note}</p>)}
                    {result.failures.map((failure) => <p key={failure} className={styles.rag__error}>{failure}</p>)}
                </div>
            )}
            {error && <p className={styles.rag__error} role="alert">{error}</p>}
        </section>
    );
}
