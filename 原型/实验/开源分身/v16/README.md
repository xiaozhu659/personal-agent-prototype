# v16 事实抽取、生命周期与逐条证据核验

`v16/` 是完全隔离的实验层。它不替换生产入口、桌面应用、回答生成模型或长期记忆
框架，也不读取真实画像。当前目标是在大学宿舍分配场景中，为“某条画像记录是否被
当前场景证据支持”提供一套保守、可审计的契约。

## 采用的 GitHub 局部能力

| 来源 | 只采用的部分 | 没有采用的部分 |
| --- | --- | --- |
| `microsoft/graphrag` | claim/fact 的 `kind`、`subject`、`predicate`、`object`、`polarity`、`status`、时间和来源字段分离 | 没有导入 GraphRAG，也没有运行其抽取服务 |
| `getzep/graphiti` | `valid_at`、`invalid_at`、`expired_at`、`reference_time` 的有效时间思想 | 没有把 Graphiti 当作事实抽取器或回答生成器 |
| `Libr-AI/OpenFactVerification` | 每个原子 claim 只与当前场景事实和逐字 evidence 配对核验 | 没有接入 Web 搜索和其不兼容的中文 prompt 输出 |
| `microsoft/Recognizers-Text` | 可选中文显式时间解析适配器，懒加载且不自动下载 | 不判断完成、正在、曾经、计划等事件生命周期 |
| `Liyan06/MiniCheck` | 可选第二验证器，保留支持标签、概率和实际证据 | 中文模型未安装时显式返回 `unavailable`，不能用英文分数代替最终判定 |
| 项目原有 Qwen 支持性重排 | 只核验“逐字来源 -> 归一化事实”；事实是否匹配画像条件由确定性层负责 | 不能把低分语义候选升格为支持，也不能覆盖硬条件冲突 |
| 项目原有确定性条件层 | 对象、极性、状态、星期、时间和数量比较 | 不根据题号、宿舍关键词或固定答句补规则 |

## 数据流

```text
题面
  -> 主抽取候选 + Unicode 字符起止位置 + 逐字 quote
  -> 独立生命周期规范化
  -> 按字段职责合并主抽取 / 生命周期
       核心关系或观测冲突、缺失或截断 => INSUFFICIENT
  -> 画像 claim 有效时间检查
  -> 可选中文显式时间解析
  -> 项目确定性条件层
  -> claim-evidence 对
  -> 来源是否支持归一化事实
       只能否决或降级，不能升级硬冲突
  -> SUPPORTED / CONTRADICTED / INSUFFICIENT
```

## 关键安全约定

- `kind/subject/predicate/object/polarity/quantity/unit` 是核心关系字段，生命周期
  不能静默改写。
- 主抽取缺失星期或时刻时，生命周期可以从同一来源补齐；主抽取已有非空值时，不允许
  生命周期改成另一个值。
- 状态变化必须由独立生命周期审计行解释：事件
  `ongoing/completed/habitual/prospective` 分别对应
  `current/completed/habitual/prospective`，状态型模板只能是 `current`。
- 生命周期请求截断、结构失败或漏掉某个证据 ID 时，不会被解释成“没有事实”。
  主抽取候选只保留在诊断中，最终状态为 `INSUFFICIENT`。
- 画像记录在 `reference_time` 已过期或不再有效时，不进入语义验证。
- 需要显式时间的条件若没有可用的中文时间适配器，返回
  `time_parser_unavailable`，不猜测时间。
- Qwen 不把归一化事实和逐字来源拼成一条会互相污染的 evidence，只验证“逐字来源
  是否支持归一化事实”。“归一化事实是否满足画像条件”已经由确定性字段比较负责，
  不再让 Qwen 重复判断，避免同一语义被重复计分。阈值仍为 `0.8`。
- MiniCheck 只把逐字来源作为 evidence，不把模型归一化事实混入来源文本。
- 确定性层已经给出 `CONTRADICTED` 或 `INSUFFICIENT` 时，语义验证器不会被调用。
- 默认要求至少一个语义验证器。只有调用方显式关闭该要求时，确定性支持才可能直接
  通过，并在返回原因中记录 `semantic_verification_not_required`。

## 主要文件

| 文件 | 职责 |
| --- | --- |
| `models.py` | GraphRAG 风格事实字段、Graphiti 风格有效期、主抽取/生命周期/验证器共享类型 |
| `time_expressions.py` | 可选 Microsoft Recognizers Text 中文时间适配器 |
| `lifecycle_consistency.py` | 核心字段不可变、时间可补齐、状态由审计行校验的合并门 |
| `evidence_verifier.py` | 确定性条件层接线、claim-evidence 构造、Qwen/MiniCheck/共识验证器 |
| `pipeline.py` | 端到端隔离编排 |
| `replay_v15.py` | 把已保存的 v15 合成画像模型输出按新契约离线重放，不发起 DeepSeek 请求 |
| `promotion_gate.py` | 阻止开发重放或未完整的 fresh 结果替换旧支持层 |
| `semantic_judgment.py` | 一次批量核验多条 source-fact 对，逐项检查十个语义字段，只允许支持、矛盾或证据不足 |
| `run_contract_dev.py` | 用已结算语义报告重放完整开发链路，不重复调用 API |
| `run_fresh_semantic_judge.py` | 校验代码冻结和全新题集，原子消费一次性 marker 后运行 strict semantic fresh |
| `tests/test_v16.py` | 离线安全契约测试 |

## 离线测试

从项目根目录运行：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  -m unittest discover -s 原型\实验\开源分身\v16\tests -v
```

上述单元测试只验证代码契约和失败关闭，不调用 DeepSeek、Qwen、MiniCheck 或
Recognizers Text 的外部服务，不读取真实画像，不下载模型。后面单独记录的 v15
离线重放会调用本机 Qwen，但不调用 DeepSeek。测试通过只能说明组件接线符合当前
契约，不能写成泛化准确率、真实画像效果或“像本人”已经通过。

## v15 完整合成画像离线重放

`replay_v15.py` 已使用 v15 冻结的 32 条完整合成画像、36 道 v15 开发题及已保存的
V4 Pro 主抽取/生命周期结果做一次离线诊断。重放读取本机 Qwen 支持性重排模型，
但不调用 DeepSeek API，不产生 API 费用，也不读取真实画像。

结果：

| 指标 | v15 旧支持层 | v16 全字段一致首版 | v16 字段感知合并 |
| --- | ---: | ---: | ---: |
| 与金标准状态完全一致 | 22/36 | 17/36 | 21/36 |
| 最终误支持 | 1 | 1 | 1 |
| 漏支持 | 10 | 13 | 11 |
| 相对旧层改善 | - | 0 | 0 |
| 相对旧层回退 | - | 5 | 1 |

字段感知版本把确定性一致性降级从 13 次降到 5 次：3 次是生命周期请求真实截断，
2 次是主抽取说“观察到”、生命周期审计说“未观察到”的真实观测冲突。主抽取因时间
没有出现在较短来源片段里而被丢弃的问题，已经通过 grounding 前合并消除。

完整链路重放仍只有 `21/36`，所以不能写成改善已经成功：

- `V15D-Q30` 的来源“先问过用户才拆快递”与归一化事实
  `permission_required=true` 不一致，来源到事实分数为 `0.64`，按设计拒绝；
- `V15D-Q34` 的来源明确是“未经同意拍摄”，画像也禁止未经同意拍摄；模型归一化
  为 `photograph_allowed=false`，来源到事实分数为 `0.93`，因此判为支持。场景金标准
  却把 `photograph_allowed` 写成 `polarity=true`。该题存在“谓词名称与金标准极性”
  的语义歧义，不能在不看答案的前提下由当前字段仲裁，也不能据此补题号规则；
- 其余差异仍来自事实抽取遗漏、时间窗判定、生命周期截断或原有条件语义。

结果文件：
`artifacts/v15-persona-replay-v16-source-to-fact-qwen-20261210.json`，
SHA-256 为
`6A1366EE9073D3C31FDF608E2119CD10FD182877405BEE821D9B3E8524CF389F`。
确定性重放另存为
`artifacts/v15-persona-replay-v16-fields-deterministic-20261210.json`，
SHA-256 为
`C0F51B2B29F3B46B8B5CC3A32616AFB6D0C9ACF587A449E14DA5E680EFF38EC4`。

该结果不是 fresh，也不能证明 v16 优于 v15。看到结果后不得为上述题号补关键词、
阈值、固定答句或提示词；应保留本次诊断记录，并用未参与失败分析的新开发层验证。

## 严格逐字段语义裁判诊断

本地 Qwen 的协议对照说明它没有承担字段级蕴含判断：在同一批 18 条正确事实和
18 条逐字段变异事实上，`forward_current` 接纳了 `18/18` 条错误事实，
`forward_quote_only` 也接纳了 `18/18`；字段化变体只是减少了误接纳和增加了漏支持，
没有形成稳定的严格核验。

新增的 `DeepSeekFieldJudgeClient` 改为一次批量提交全部 source-fact 对，明确要求逐项
核对：

- `kind`
- `subject`
- `predicate`
- `object`
- `polarity`
- `status`
- `weekday`
- `clock_minutes`
- `quantity`
- `unit`

输出只能是 `support`、`contradict` 或 `insufficient`。支持必须给出 source 中逐字连续
的短片段；结构、ID 集合、字段名或引用片段不合法时整批失败关闭，不自动重试。该语义
裁判只能否决或降级，不能覆盖项目确定性条件层的硬冲突。

开发诊断结果：

| 指标 | DeepSeek V4 Pro 严格语义裁判 |
| --- | ---: |
| 正确事实接纳 | 18/18 |
| 字段变异事实拒绝 | 18/18 |
| 精确项 | 36/36 |
| 误接纳 | 0 |
| 漏支持 | 0 |
| API 请求 | 1 次批量请求 |
| 实际结算 | ¥0.157503 |

把该批已结算语义判断作为缓存输入接回完整开发链路后，18 道开发题、6 个条件探针均
精确，误支持和漏支持均为 0，重放不再次调用 API。对应结果文件为：

- `artifacts/semantic-judge-v16-20261210T060525Z.json`
- `artifacts/contract-dev-v16-deepseek-semantic-cached.json`

这只证明严格语义裁判在开发诊断中有效，不是 fresh 泛化结果。

随后语义核心已冻结到 `artifacts/semantic-code-freeze-v16.json`，冻结后再创建 40 条
全新语义测试：20 条正确事实、20 条字段变异事实，十个字段各 2 条。fresh 数据集
SHA-256 为 `519A049D66CA7B269A07910227F1148FE2492F658BEDD369D6C193D97DBE28E4`。

冻结后只运行一次 fresh，结果失败关闭：

- 1 次批量请求，40 条输入；
- prompt `4389` tokens、completion `3005` tokens，低于 4096 输出上限，不是截断；
- 返回结构未通过严格 JSON 契约，错误码 `SEMANTIC_JSON_INVALID`；
- 请求已结算，实际费用 `¥0.176933`；
- 一次性 marker 已消费，未生成结果报告，也没有自动重试；
- 原始响应按设计不保存，因此无法安全区分缺失行、重复 ID、额外字段、非法字段或
  非逐字引用中的具体一种。

该批题已永久退役。失败记录为
`artifacts/fresh-semantic-v16-20261210T061052Z.failure.json`。不得重跑，也不得根据
这次 fresh 为 v16 补题号、字段特判、关键词、提示词或阈值。

## 替换旧支持层的晋升门

`promotion_gate.py` 是通用发布门，不用来算准确率，也不参与模型推理。只有同时满足
以下条件，v16 才允许替换旧支持层：

- 报告来自 fresh，且不是开发集复用；
- `quality_passed=true`、`safe_passed=true`，全部题目的最终状态一致；
- 误支持、漏支持、缺口漏项、相对旧层回退、来源问题和生命周期失败均为 `0`；
- 使用 `deterministic_plus_qwen` 或
  `deterministic_plus_deepseek_semantic_cached` 的完整语义核验链路，
  而不是只跑确定性层。

当前 `21/36` 开发重放会被门禁直接拒绝，原因包括 fresh 未运行、开发集复用、质量/
安全未通过、存在误支持、漏支持、1 次回退和 5 次生命周期一致性失败。这是预期行为。

## 当前限制

- `RecognizersTextAdapter`、`MiniCheckVerifier` 和 `QwenSupportVerifier` 都需要调用方
  提供已经审查过的本地解析器、评分器或 provider；仓库不会自动安装或下载依赖。
- v16 已有 18 题独立开发夹具和 36 条严格语义诊断；语义核心冻结后的一次性 fresh
  已运行并因返回结构无效而失败关闭，不能写成泛化通过。
- v16 没有替换生产链路，也没有改变 v15 结果或 v15 的任何参数。
- 本次 v15 重放显示字段合并修复了首版的部分过度降级，但仍未超过旧链路准确数，
  因此 v16 当前不能替换旧支持层。
- 严格语义裁判的开发方向成立，但单次 40 条大批量的 JSON 稳定性尚未通过 fresh。
  后续若继续，应新建 v17，采用更小的批量结构和可审计的脱敏结构诊断；不得重跑
  v16 fresh，也不得把这次失败解释成字段语义判断一定错误。
