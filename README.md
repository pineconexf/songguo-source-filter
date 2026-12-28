# songguo-source-filter

**松果信源筛选器**：把上百个 RSS 源每天涌入的数百上千篇文章，用纯规则打分（**零 token**）筛出 topN 候选，大模型只碰幸存者。

**Songguo Source Filter**: compress hundreds of daily RSS articles into top-N candidates with pure rule-based scoring (**zero tokens**), so your LLM only touches the survivors.

## 为什么这么设计 / Why

低价大模型吃掉的不是「智能任务」市场，是「**批量 + 结构化 + 容错**」市场。正确姿势不是给模型降配，是改任务结构：把 98% 的量交给规则层（0 token），模型只做最后 2% 的综合。

The cheap-model opportunity is not "smart tasks" — it's **batch + structured + fault-tolerant** work. Don't downgrade the model; restructure the task: let a rule layer (0 tokens) digest 98% of the volume, and let the model handle only the last 2%.

> The filter is the product. ——过滤器才是产品本身。

## 快速开始 / Quick Start

```bash
python scripts/source_filter.py \
    --sources sources.json \
    --articles articles.jsonl \
    --top 50 \
    --out candidates.jsonl
```

输入两个文件：

- `sources.json`：源清单，`[{"source_id": "...", "tier": "T1|T1.5|T2", "name": "..."}]`
- `articles.jsonl`：文章流，`{"article_id", "source_id", "title", "excerpt", "bodylen", "published_at"}`

输出 `candidates.jsonl`：topN 候选，每条带打分明细（score/srate/age_h/topic_hits）。

权重可用 `--weights weights.json` 覆盖，主题词用 `--topic-words words.txt` 换成你自己领域的词表。

## 打分权重（默认值） / Default Weights

| 信号 | 权重 | 说明 |
|---|---|---|
| 源历史入选率 srate | ≤40 | 该源过去文章进入 topN 的比例——「这个源以前靠谱吗」；冷启动按 0.5 兜底 |
| 时效 | ≤25 | 时效窗口（默认 24h）内线性衰减 |
| 主题词命中 | ≤20 | 标题+摘要命中关注域关键词，T1 源加权 |
| 正文长度 | ≤12 | <200 字记 0，6000 字以上封顶 |
| 源等级加分 | +2~3 | T1/T1.5 源直接加分 |
| 官方数据类 | +8 | 标题含官方数据/财报/统计字样 |

满分 88。两道保险：**标题相似度去重**（Jaccard≥0.62 降分×0.35）+ **单源限额**（默认 8 条）。

## 实测 / Benchmarks

本机生产信源池对照测试：**2799 篇真实文章 → top50，0.4 秒**，全程零 token、零第三方依赖（纯 Python 标准库）。

Local benchmark: 2,799 real articles → top-50 in 0.4s, zero tokens, stdlib only.

## 失效边界 / Limitations

| 场景 | 处理 |
|---|---|
| 深度结论（行业研究/投资判断） | 规则层只负责筛，结论必须人工核数 |
| 对外正式文本 | 低价模型 AI 感重，人感任务用旗舰或人工重写 |
| 长任务中途换模型 | 免费额度中断会导致产出风格断裂，锁定单一模型 |
| 输入本身是垃圾 | 便宜模型没有防御力，规则层必须挡在模型前面 |

## 来源 / Origin

架构与实测数据来自「松果商业笔记」AI 应用笔记系列第 4 篇：《低价大模型吃掉批量任务市场》。

## License

MIT
