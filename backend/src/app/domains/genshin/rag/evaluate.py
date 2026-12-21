"""离线检索评估：对比 dense / hybrid / hybrid+rerank 的 Recall@k 与 MRR。

评估集按素材与问题类型分组，输出整体与分类指标，便于定位弱项：

    uv run python -m app.domains.genshin.rag.evaluate
    uv run python -m app.domains.genshin.rag.evaluate --top-k 6 --out ../idoc/tmp/eval_report.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.domains.genshin.config import TOP_K
from app.core.logging import setup_logging
from app.domains.genshin.rag.retriever import get_hits

# 评估集：query + 期望命中关键词（任一命中即算相关）+ 类型/来源过滤 + 分类
CASES: list[dict] = [
    # PDF-元信息
    {"category": "PDF-元信息", "query": "《日月全事》的观前提醒说了什么", "keywords": ["观前提醒", "同人周边"], "doc_type": "pdf"},
    {"category": "PDF-元信息", "query": "《日月全事》的版本号和编者是谁", "keywords": ["3.2版"], "doc_type": "pdf"},
    {"category": "PDF-元信息", "query": "《日月全事》的独创内容有哪些", "keywords": ["独创内容"], "doc_type": "pdf"},
    {"category": "PDF-元信息", "query": "《日月全事》附赠了哪些配套文件", "keywords": ["附赠"], "doc_type": "pdf"},

    # PDF-历史纪年
    {"category": "PDF-历史纪年", "query": "提瓦特的七王时代", "keywords": ["七王时代"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "龙与降临者之战", "keywords": ["龙与降临者"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "天理统一文明", "keywords": ["天理统一文明"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "3000多年前的葬火之战", "keywords": ["葬火之战"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "风龙时代", "keywords": ["风龙时代"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "2000年前的后魔神战争时代", "keywords": ["后魔神战争"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "天理沉寂后的第一王座", "keywords": ["第一王座"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "判罚之钉的隐喻", "keywords": ["判罚之钉"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "三月一星是什么", "keywords": ["三月一星"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "天理与四影执政", "keywords": ["四影"], "doc_type": "pdf"},
    {"category": "PDF-历史纪年", "query": "至冬妖精总结", "keywords": ["至冬妖精"], "doc_type": "pdf"},

    # PDF-地区与组织
    {"category": "PDF-地区与组织", "query": "白沙皇时代的主要人物", "keywords": ["白沙皇时代主要人物"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "璃月 辞行久远之躯", "keywords": ["辞行久远之躯"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "雷电真时代发生了什么", "keywords": ["雷电真"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "雷电五传的来历", "keywords": ["雷电五传"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "稻妻的三奉行", "keywords": ["三奉行"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "赤王重建绿洲", "keywords": ["赤王重建绿洲"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "沙漠群王时代", "keywords": ["沙漠群王"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "树王与厄歌莉娅", "keywords": ["厄歌莉娅"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "水仙童话", "keywords": ["水仙童话"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "纳西妲时代的教令院", "keywords": ["教令院"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "温迪时代对劳伦斯家族的流放", "keywords": ["劳伦斯"], "doc_type": "pdf"},
    {"category": "PDF-地区与组织", "query": "魔女会", "keywords": ["魔女会"], "doc_type": "pdf"},

    # PDF-人物与书籍
    {"category": "PDF-人物与书籍", "query": "对散兵更换刀匠图纸事件的批注", "keywords": ["刀匠"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "愚人众执行官的职责与成员", "keywords": ["执行官"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "冰之女皇时代的愚人众组织及主要成员", "keywords": ["愚人众组织"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "伊涅芙女士是谁", "keywords": ["伊涅芙"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "昆图尔的故事", "keywords": ["昆图尔"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "白马仙人", "keywords": ["白马仙人"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "帝君尘游记", "keywords": ["帝君尘"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "1000年前的帕西法尔", "keywords": ["帕西法尔"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "未竟苍星的哲学", "keywords": ["未竟苍星"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "塞西莉亚的哲学", "keywords": ["塞西莉亚"], "doc_type": "pdf"},
    {"category": "PDF-人物与书籍", "query": "论太阳高车史料阳辔之遗的真实性", "keywords": ["阳辔"], "doc_type": "pdf"},

    # 关系图（人名含 OCR 用字变体，任一写法命中即可）
    {"category": "关系图", "query": "天使长与阿那卡尔西的关系", "keywords": ["天使长"], "doc_type": "graph"},
    {"category": "关系图", "query": "雅莉亚涅·莫雷芙娜与天使长的关系", "keywords": ["雅莉亚涅"], "doc_type": "graph"},
    {"category": "关系图", "query": "冰龙王残骸利用了哪些人", "keywords": ["冰龙王残骸"], "doc_type": "graph"},
    {
        "category": "关系图",
        "query": "穆斯基斯莱沃·博德瓦洛维奇的人物关系",
        "keywords": ["穆斯季斯莱沃", "穆斯蒂斯莱沃", "穆斯基斯莱沃"],
        "doc_type": "graph",
    },
    {"category": "关系图", "query": "博德瓦尔与穆斯季斯莱沃的关系", "keywords": ["博德瓦尔"], "doc_type": "graph"},
    {"category": "关系图", "query": "格露瓦莎·丝翠维莎收养了谁", "keywords": ["格露瓦莎"], "doc_type": "graph"},
    {"category": "关系图", "query": "贝妮格娜与薇斯纳·丝翠维莎的关系", "keywords": ["贝妮格娜"], "doc_type": "graph"},
    {"category": "关系图", "query": "安娜丝塔夏作为执行官辅佐了谁", "keywords": ["安娜丝塔夏"], "doc_type": "graph"},
    {"category": "关系图", "query": "阿列克夏·雅里兹列维奇与穆斯季斯莱沃的关系", "keywords": ["阿列克夏"], "doc_type": "graph"},
    {"category": "关系图", "query": "拉夫洛维奇曾效力于谁", "keywords": ["拉夫洛维奇"], "doc_type": "graph"},
    {"category": "关系图", "query": "佩尤特尔-柳德维格·波兹维茨德维奇继任风仙大公", "keywords": ["佩尤特尔"], "doc_type": "graph"},

    # 历史时间线表（3.png）
    {"category": "历史时间线表", "query": "提瓦特历史时间线的整理者是谁", "keywords": ["整理者"], "doc_type": "table", "source_contains": "3."},
    {"category": "历史时间线表", "query": "提瓦特历史时间线的龙时代", "keywords": ["龙时代"], "doc_type": "table", "source_contains": "3."},
    {"category": "历史时间线表", "query": "提瓦特历史时间线里的葬火与魔神战争", "keywords": ["葬火", "魔神战争"], "doc_type": "table", "source_contains": "3."},
    {"category": "历史时间线表", "query": "提瓦特历史时间线里的坎瑞亚", "keywords": ["坎瑞亚"], "doc_type": "table", "source_contains": "3."},
    {"category": "历史时间线表", "query": "提瓦特历史时间线的七国区域", "keywords": ["七国", "蒙德", "稻妻"], "doc_type": "table", "source_contains": "3."},

    # 剧情线性观看顺序表（4.png）
    {"category": "观看顺序表", "query": "原神剧情线性观看顺序的序章第一篇", "keywords": ["序章第一篇"], "doc_type": "table", "source_contains": "4."},
    {"category": "观看顺序表", "query": "原神剧情线性观看顺序的间章第二篇", "keywords": ["间章第二篇"], "doc_type": "table", "source_contains": "4."},
    {"category": "观看顺序表", "query": "原神剧情线性观看顺序的第三章第四篇", "keywords": ["第三章 第四篇"], "doc_type": "table", "source_contains": "4."},
    {"category": "观看顺序表", "query": "原神剧情线性观看顺序的安柏任务", "keywords": ["安柏"], "doc_type": "table", "source_contains": "4."},
    {"category": "观看顺序表", "query": "原神剧情线性观看顺序的凯亚孔雀羽篇", "keywords": ["凯亚"], "doc_type": "table", "source_contains": "4."},
]

MODES = [
    ("dense", {"hybrid": False, "use_rerank": False}),
    ("hybrid", {"hybrid": True, "use_rerank": False}),
    ("hybrid+rerank", {"hybrid": True, "use_rerank": True}),
]


def _is_relevant(hit: dict, case: dict) -> bool:
    if case.get("doc_type") and hit.get("doc_type") != case["doc_type"]:
        return False
    if case.get("source_contains") and case["source_contains"] not in str(hit.get("source", "")):
        return False
    content = str(hit.get("content", "")).lower()
    return any(keyword.lower() in content for keyword in case["keywords"])


def evaluate_case(case: dict, top_k: int, **kwargs) -> tuple[bool, float, int | None]:
    hits = get_hits(case["query"], top_k=top_k, use_cache=False, **kwargs)
    for rank, hit in enumerate(hits, start=1):
        if _is_relevant(hit, case):
            return True, 1.0 / rank, rank
    return False, 0.0, None


def _summarize(rows: list[dict], key: str | None = None) -> dict:
    selected = [row for row in rows if key is None or row["category"] == key]
    if not selected:
        return {"count": 0, "recall": 0.0, "mrr": 0.0}
    return {
        "count": len(selected),
        "recall": round(sum(1.0 for row in selected if row["hit"]) / len(selected), 4),
        "mrr": round(sum(row["reciprocal_rank"] for row in selected) / len(selected), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="原神知识库检索评估")
    parser.add_argument("--top-k", type=int, default=TOP_K)
    parser.add_argument("--out", default="", help="可选：保存评估明细 JSON 路径")
    args = parser.parse_args()
    setup_logging()

    categories = list(dict.fromkeys(case["category"] for case in CASES))
    report = {}
    print(f"评估集 {len(CASES)} 条，top_k={args.top_k}，分类：{len(categories)} 类")
    for mode_name, kwargs in MODES:
        rows = []
        for case in CASES:
            hit, reciprocal_rank, rank = evaluate_case(case, args.top_k, **kwargs)
            rows.append({
                "category": case["category"],
                "query": case["query"],
                "hit": hit,
                "rank": rank,
                "reciprocal_rank": round(reciprocal_rank, 4),
            })
        overall = _summarize(rows)
        by_category = {category: _summarize(rows, category) for category in categories}
        report[mode_name] = {
            "recall": overall["recall"],
            "mrr": overall["mrr"],
            "by_category": by_category,
            "cases": rows,
        }
        print(f"{mode_name:14s} Recall@{args.top_k}={overall['recall']:.4f}  MRR={overall['mrr']:.4f}")
        for category in categories:
            item = by_category[category]
            print(
                f"  {category:10s} n={item['count']:2d} "
                f"Recall@{args.top_k}={item['recall']:.4f}  MRR={item['mrr']:.4f}"
            )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"明细已保存: {out_path}")


if __name__ == "__main__":
    main()
