#!/usr/bin/env python3
"""songguo-source-filter —— RSS 信源池零 token 规则打分器

输入：sources.json（源清单）+ articles.jsonl（文章流）
输出：candidates.jsonl（topN 候选，带打分明细）

用法：
  python source_filter.py --sources sources.json --articles articles.jsonl \
      --top 50 --out candidates.jsonl

权重可经 --weights weights.json 覆盖（默认权重见 SKILL.md）。
"""
import argparse
import json
import re
from datetime import datetime, timezone

DEFAULT_WEIGHTS = {
    "srate_max": 40.0,
    "fresh_max": 25.0,
    "topic_max": 20.0,
    "topic_per_hit": 3.5,
    "bodylen_max": 12.0,
    "tier_bonus": {"T1": 3.0, "T1.5": 2.5, "T2": 1.0},
    "official_data_bonus": 8.0,
    "dedup_jaccard": 0.62,
    "dedup_penalty": 0.35,
    "per_source_cap": 8,
}

DEFAULT_TOPIC_WORDS = [
    "AI", "大模型", "芯片", "算力", "半导体", "供应链", "宏观", "降息",
    "利率", "通胀", "财报", "营收", "并购", "投资", "产能", "政策",
]

OFFICIAL_DATA_PAT = re.compile(r"官方数据|统计局|央行|财报|营收|同比|环比|库存|产量|出货")


def _atoms(s):
    return set(re.findall(r"[\w\u4e00-\u9fff]+", (s or "").lower()))


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _parse_iso(ts):
    """解析 ISO 时间，无时区按 UTC 处理，失败返回 None。"""
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", required=True, help="源清单 JSON：[{source_id, tier, ...}]")
    ap.add_argument("--articles", required=True, help="文章 JSONL：{article_id, source_id, title, excerpt, bodylen, published_at}")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--out", required=True)
    ap.add_argument("--weights", help="权重覆盖 JSON")
    ap.add_argument("--topic-words", help="主题词文件（每行一词），默认内置通用词表")
    ap.add_argument("--window-hours", type=int, default=24, help="时效窗口（小时）")
    ap.add_argument("--now", help="ISO 时间锚（测试用），默认当前 UTC")
    args = ap.parse_args()

    W = dict(DEFAULT_WEIGHTS)
    if args.weights:
        W.update(json.load(open(args.weights, encoding="utf-8")))
    topic_words = DEFAULT_TOPIC_WORDS
    if args.topic_words:
        topic_words = [w.strip() for w in open(args.topic_words, encoding="utf-8") if w.strip()]

    sources = {s["source_id"]: s for s in json.load(open(args.sources, encoding="utf-8"))}
    articles = [json.loads(l) for l in open(args.articles, encoding="utf-8") if l.strip()]
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)

    # srate：源历史入选率（文章带 shortlisted 字段则统计；样本<5 条按 0.5 冷启动兜底）
    hist = {}
    for a in articles:
        h = hist.setdefault(a["source_id"], [0, 0])
        h[1] += 1
        if a.get("shortlisted"):
            h[0] += 1

    scored = []
    for a in articles:
        sid = a["source_id"]
        src = sources.get(sid, {})
        tier = src.get("tier", "T2")
        h, t = hist.get(sid, (0, 0))
        rate = (h / t) if t >= 5 else 0.5

        s = 0.0
        # 1) 源历史入选率（≤40）
        s += min(W["srate_max"], rate * W["srate_max"] * 1.25)
        # 2) 时效（≤25，窗口内线性衰减）
        pa = _parse_iso(a.get("published_at", ""))
        age_h = max(0.0, (now - pa).total_seconds() / 3600) if pa else args.window_hours
        s += max(0.0, W["fresh_max"] * (1 - age_h / max(1, args.window_hours)))
        # 3) 主题词命中（≤20，T1 源加权）
        text = (a.get("title", "") + " " + a.get("excerpt", "")).lower()
        hits = sum(1 for w in topic_words if w.lower() in text)
        s += min(W["topic_max"], hits * W["topic_per_hit"] * (2 if tier.startswith("T1") else 1))
        # 4) 正文长度（≤12：<200 字记 0；6000 字以上封顶）
        bl = a.get("bodylen") or 0
        if bl >= 200:
            s += W["bodylen_max"] if bl >= 6000 else W["bodylen_max"] * (0.5 + 0.5 * (bl - 200) / 5800)
        # 5) 源等级加分
        s += W["tier_bonus"].get(tier, 0.0)
        # 6) 官方数据类加分
        if OFFICIAL_DATA_PAT.search(a.get("title", "")):
            s += W["official_data_bonus"]

        scored.append({
            "article_id": a.get("article_id"), "source_id": sid,
            "source_name": src.get("name") or a.get("source_name"),
            "title": a.get("title"), "url": a.get("url"),
            "published_at": a.get("published_at"),
            "tier": tier, "score": round(s, 1), "srate": round(rate, 3),
            "age_h": round(age_h, 1), "topic_hits": hits, "bodylen": bl,
        })

    scored.sort(key=lambda x: -x["score"])

    # 两道保险：标题去重（Jaccard≥阈值降分×penalty）+ 单源限额
    kept, atom_cache, per_source = [], {}, {}
    for item in scored:
        sid = item["source_id"]
        if per_source.get(sid, 0) >= W["per_source_cap"]:
            continue
        at = _atoms(item["title"])
        for k in kept:
            if jaccard(at, atom_cache[k["article_id"]]) >= W["dedup_jaccard"]:
                item["score"] = round(item["score"] * W["dedup_penalty"], 1)
                item["dedup_of"] = k["article_id"]
                break
        atom_cache[item["article_id"]] = at
        per_source[sid] = per_source.get(sid, 0) + 1
        kept.append(item)

    kept = kept[:args.top]
    for i, item in enumerate(kept, 1):
        item["rank"] = i
    with open(args.out, "w", encoding="utf-8") as f:
        for item in kept:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"scored={len(scored)} kept={len(kept)} -> {args.out}")


if __name__ == "__main__":
    main()
