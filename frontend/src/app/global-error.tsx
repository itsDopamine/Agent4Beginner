"use client";

export default function GlobalError({
    error,
    reset,
}: {
    error: Error & {digest?: string};
    reset: () => void;
}) {
    return (
        <html lang="zh-CN">
            <body
                style={{
                    margin: 0,
                    minHeight: "100vh",
                    display: "grid",
                    placeItems: "center",
                    padding: 32,
                    background: "#f6f1e6",
                    color: "#3d3027",
                    fontFamily: "system-ui, sans-serif",
                }}
            >
                <main style={{maxWidth: 420, textAlign: "center"}}>
                    <h1 style={{margin: "0 0 10px", fontSize: 24}}>应用出了点状况</h1>
                    <p style={{margin: "0 0 22px", fontSize: 14, lineHeight: 1.75}}>
                        {error.message || "页面无法正常加载，请稍后重试。"}
                    </p>
                    <button
                        type="button"
                        onClick={() => reset()}
                        style={{
                            padding: "9px 18px",
                            border: "none",
                            borderRadius: 999,
                            background: "#b4532b",
                            color: "#fffaf2",
                            fontSize: 13.5,
                            cursor: "pointer",
                        }}
                    >
                        再试一次
                    </button>
                </main>
            </body>
        </html>
    );
}
