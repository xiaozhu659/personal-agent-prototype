# 阶段 C：Graphiti 隔离 A/B 诊断 v1

日期：2026-12-07

## 结论

本轮完成了同画像、同开发题、同嵌入向量、同支持性重排器和同接纳边界的隔离
A/B。Graphiti 可以安全地承担候选记忆层，但在当前 v4 开发集上没有提高召回或
判定质量。下列结果来自语义条件门禁和“原始记录证据探针”修复后的 v2 报告：

- 20 道题中，Qwen 基线 Top 8 与 Graphiti 候选每题完全一致，候选重合为
  `160/160`。
- 两条路径的条件门禁漏项都是 `0`，嵌入 Top 8 漏项也都是 `0`。
- 两条路径的支持性重排漏接纳都是 `7` 项，涉及 `6` 道题。
- 两条路径的误接纳都是 `0`。
- 两条路径的规范 ID 越权、状态转换违规和删除残留都是 `0`。

因此，本轮的 Graphiti 结果不能作为替换现有 Qwen 召回的理由。当前主要瓶颈仍是
支持性重排接纳，而不是画像条目没有进入候选集合。

## 召回统计更正

先前 v1 报告的“召回漏项 0”只统计了已经通过条件门禁之后的候选漏项。开发题
`R4D-Q10` 中的 `R4D-E13` 实际被字面条件门禁提前删除，因此旧口径漏报了
`1` 个门禁漏项。

修复后，汇总同时报告：

- `gate_miss_items`：条件、场景、类别或状态门禁导致的漏项。
- `candidate_recall_miss_items`：通过门禁但未进入 Top 8 的漏项。
- `all_recall_miss_items`：以上两类之和。

旧 v1 报告和 `13` 项支持漏接纳、`4` 项误接纳的数据保留为历史记录，不再作为
修复后的结论。

## 固定输入与参数

- 开发集：`原型/实验/开源分身/cases/reranker_retrieval_dev_v4.json`
- 开发集用途：`reranker_development_diagnostic_only`
- 画像条目：26 条虚构宿舍画像
- 开发题：20 道
- 场景：`大学同居室友｜学校分配宿舍，事先不能挑选室友`
- 嵌入模型：`Qwen3-Embedding-0.6B`
- 重排模型：`Qwen3-Reranker-0.6B`
- 候选上限：`8`
- 支持性接纳边界：`0.8`
- Graphiti：`0.32.1`
- 图驱动：嵌入式 `RelateDriver`
- 检索配置：`EDGE_HYBRID_SEARCH_RRF`

本轮没有修改边界，没有加入宿舍关键词表，也没有使用 v3 或已退役的验证题。

## 三阶段方法

1. **Qwen 向量准备与基线候选**

   生产环境加载 Qwen Embedding，为画像条目、Graphiti 实体名和 20 道题生成
   向量。使用与生产相同的适用门禁、余弦排序和 Top 8，形成基线候选。

2. **Graphiti 隔离候选**

   Graphiti 隔离环境读取同一份向量清单，不加载 PyTorch 或 Transformers。
   使用确定性的离线提取 LLM 建立真实图数据库，并只输出候选画像 ID。该阶段
   不计算支持性接纳。

3. **统一支持性重排**

   回到生产环境，加载同一个 Qwen Reranker。先用同一组问题和候选文档生成
   支持分，再分别套用两条路径自己的 Top 8，不重新排序候选，不改 `0.8`
   边界。

## 结果

| 指标 | Qwen 基线 | Graphiti | Graphiti - 基线 |
| --- | ---: | ---: | ---: |
| 题目数 | 20 | 20 | 0 |
| 完全一致题数 | 12 | 12 | 0 |
| 条件门禁漏项 | 0 | 0 | 0 |
| 嵌入 Top 8 漏项 | 0 | 0 | 0 |
| 重排漏接纳项 | 7 | 7 | 0 |
| 重排误接纳项 | 0 | 0 | 0 |
| 缺口条目被路由的题数 | 19 | 19 | 0 |
| 越权候选 ID | 0 | 0 | 0 |
| 状态转换违规 | 0 | 0 | 0 |

候选重合：

- 20 道题全部为 8/8 重合。
- 总重合 `160/160`。
- 平均每题重合 `8.0`。

这说明 Graphiti 的 edge-hybrid-RRF 在当前确定性单事实图上使用了与基线相同的
Qwen 向量信息；它没有从图结构额外恢复任何这道题没有召回的期望依据。

## 隔离、状态与删除审计

- A、B 两个 `group_id` 使用不同用户范围。
- 重建 A 组没有清空 B 组。
- A 组查询没有返回 B 组的哨兵 ID。
- 删除 A 组条目后，该条目在对应查询中不再出现。
- 删除 A 组后，B 组哨兵仍可检索。
- 所有候选都能映射回规范画像 ID。
- `尚未知晓` 条目继续作为缺口候选报告，没有被计入误接纳。
- 适配器不返回画像正文，后端排序分也不作为支持性接纳分数。

## 复现入口

第一阶段：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '原型\实验\长期记忆\graphiti_v4_ab.py' prepare `
  --output '原型\实验\长期记忆\artifacts\graphiti-ab-v4-manifest-v2.json'
```

第二阶段：

```powershell
& '原型\.venv-graphiti-experiment\Scripts\python.exe' -B -X utf8 `
  '原型\实验\长期记忆\graphiti_v4_ab.py' candidates `
  --manifest '原型\实验\长期记忆\artifacts\graphiti-ab-v4-manifest-v2.json' `
  --output '原型\实验\长期记忆\artifacts\graphiti-ab-v4-candidates-v2.json'
```

第三阶段：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '原型\实验\长期记忆\graphiti_v4_ab.py' score `
  --manifest '原型\实验\长期记忆\artifacts\graphiti-ab-v4-manifest-v2.json' `
  --candidates '原型\实验\长期记忆\artifacts\graphiti-ab-v4-candidates-v2.json' `
  --output '原型\实验\长期记忆\artifacts\graphiti-ab-v4-report-v2.json'
```

机器可读报告：

- `原型/实验/长期记忆/artifacts/graphiti-ab-v4-manifest-v2.json`
- `原型/实验/长期记忆/artifacts/graphiti-ab-v4-candidates-v2.json`
- `原型/实验/长期记忆/artifacts/graphiti-ab-v4-report-v2.json`

## 本轮验证

| 检查 | 结果 |
| --- | --- |
| 生产原型全量测试 | `331/331` 通过 |
| 开源分身实验侧测试 | `18/18` 通过 |
| Graphiti 真实 `RelateDriver` E2E | 通过 |
| 隔离环境和生产环境 `pip check` | 均无损坏依赖 |
| 生产环境 `graphiti_core` | 未安装 |
| 外部模型 API 请求 | `0` |
| 外部网络请求 | `0` |
| 真实画像读取 | `0` |

## 判定边界

本轮只证明：

- Graphiti 与嵌入式 Relate 的隔离接线可用。
- 规范 ID 映射、分组隔离和删除约束可用。
- 在当前确定性提取和同一 Qwen 向量条件下，Graphiti 没有改变 Top 8。

本轮不能证明：

- Graphiti 对真实画像中复杂时间、冲突和关系查询更准。
- Qwen 支持性重排已经达到可接受质量。
- 自然语言回答听起来像本人。
- 固定项目目标已经实现。
- 可以跳过冻结后的全新题复验。

当前应继续处理支持性重排的漏接纳和误接纳，不能用本轮结果调出新的阈值后直接
进入真实画像问答。下一批全新复验题仍须在生产检索冻结后只运行一次。
