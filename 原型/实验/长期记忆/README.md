# Graphiti 长期记忆隔离实验

本目录只用于验证派生记忆后端，不进入桌面主路径、画像事实源或真实回答链路。

## 当前实验

`graphiti_relate_e2e.py` 使用 `graphiti-core==0.32.1`、嵌入式 `RelateDriver`、
三组虚构画像条目和完全离线的假 LLM、嵌入与重排客户端，验证：

- Graphiti 返回的 episode UUID 能映射回规范画像条目 ID。
- A、B 两个 `group_id` 不会互相召回。
- 重建 A 组不会清空 B 组。
- 删除 A 组条目后，该条目不再出现在检索结果中。
- 全过程不读取 API Key、不读取真实画像、不调用外部模型。

`graphiti_v4_ab.py` 使用同一份 v4 虚构画像、20 道开发题、Qwen 向量、Qwen
支持性重排和冻结边界，执行三阶段隔离 A/B：

- 生产环境生成 Qwen Top 8 基线与向量清单。
- Graphiti 隔离环境通过真实 `RelateDriver` 生成候选 ID。
- 生产环境用同一个 Qwen Reranker 对两条候选路径统一评分。

当前结果：两条路径每题 8/8 候选重合，候选总重合 `160/160`；召回漏项、
支持性重排漏接纳、误接纳和状态越权差值均为 0。Graphiti 接线和删除隔离通过，
但没有证明召回质量优于现有 Qwen 路径。完整记录见
`交付/阶段C-Graphiti隔离AB-v1.md`。

运行命令：

```powershell
& '原型\.venv-graphiti-experiment\Scripts\python.exe' -B -X utf8 `
  '原型\实验\长期记忆\graphiti_relate_e2e.py'
```

A/B 三阶段命令、参数和报告位置见
`交付/阶段C-Graphiti隔离AB-v1.md`。

隔离环境安装：

```powershell
& '原型\.venv-graphiti-experiment\Scripts\python.exe' -m pip install `
  -r '原型\requirements-graphiti-experiment.txt'
```

生产环境 `原型/.venv` 不应安装 `graphiti-core`。本实验通过也不证明 Graphiti
改善了本人相似度；下一步仍需使用同一冻结画像和开发题，与现有 Qwen 基线做
隔离 A/B，并分别报告漏召回、误接纳、状态越权和删除残留。

## Graphiti 0.32.1 注意事项

`Graphiti.add_episode(uuid=...)` 会先查找该 UUID；不存在时抛出
`NodeNotFoundError`，它不会按传入 UUID 新建 episode。适配器会先保存一个
确定性的 `EpisodicNode`，再调用 Graphiti 正常的提取和索引流程。
