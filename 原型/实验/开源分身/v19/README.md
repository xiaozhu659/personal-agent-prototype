# v19 全证据链语义集成与一次性复验

`v19/` 把 v17 小批次严格语义裁判通过 v18 接线接回 v15 完整合成画像、v16
确定性条件层和逐条证据核验。它不修改已退役的 v16/v17 题集，也不读取真实画像。

## 这一层解决的问题

旧 v16 开发夹具把每个 `scenario_fact` 都直接当作“原文完整支持的金标准”。这在
`V16D-Q13` 这类题上不成立：原文主体是室友，归一化事实主体却是用户。这个错误属于
夹具契约，不应通过给题号加关键词或改提示词来掩盖。

v19 明确拆开两个层次：

- `source_fact_contract`：逐字原文是否完整支持归一化场景事实；
- `expected_support`：确定性条件层最终输出 `SUPPORTED`、`CONTRADICTED` 或
  `INSUFFICIENT`。

所有 v19 正确事实都先由来源守门器确认，再生成一个字段变异事实用于严格语义核验。
题目不包含真实画像、队友答案或聊天记录。

## 数据集

- 13 个新宿舍场景，6 个最终支持、6 个最终矛盾、1 个最终未知；
- 26 条 source-fact 对：13 条正确事实 + 13 条字段变异事实；
- 字段变异覆盖八类可替换字段：主体、谓词、对象、极性、状态、星期、时刻、数量；
- 6 个条件探针；
- 数据集 SHA-256：`420C7095A43594311A580D230E51D095A0B898B8A69227FE7EA790BBFC18BE87`。

## 离线验证

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  -m unittest discover -s 原型\实验\开源分身\v19\tests -v

原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v19\run_dev.py
```

第二条命令是 dry-run，不读取 Key、不创建 marker、不发请求。离线测试和 dry-run
只能证明夹具守门、字段变异、v17→v16 接线和完整条件层可复现，不能证明 DeepSeek
在未见过的新题上泛化。

## 开发 live

只有显式提供本地已保存的 DPAPI Key 和 live 开关才会请求：

```powershell
$env:DORM_AGENT_MODEL='deepseek-v4-pro'
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v19\run_dev.py --live --use-saved-key --chunk-size 10
```

任何一批结构失败都会停止，不自动重试。报告保存已校验的
`row_id/verdict/mismatched_fields/support_quote/reason` 审计条目，但不保存原始模型
响应、API Key 或完整来源日志。

开发结果为严格语义 verdict `26/26`、完整证据链 `13/13`、条件探针 `6/6`，误接纳、
漏支持和 grounding 问题均为 `0`。3 次请求全部结算，花费 `¥0.304290`。

## fresh 一次性入口与保护

冻结后另建 11 个新宿舍场景、22 条 source-fact 对和 6 个条件探针。fresh 入口为
`run_fresh_once.py`，输入必须同时给出数据集、代码冻结清单和 fresh 封存清单：

```powershell
$env:DORM_AGENT_MODEL='deepseek-v4-pro'
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v19\run_fresh_once.py `
  --dataset 原型\实验\开源分身\v19\cases\full_chain_semantic_fresh_v19_once.json `
  --freeze 原型\实验\开源分身\v19\artifacts\full-chain-semantic-code-freeze-v19.json `
  --fresh-seal 原型\实验\开源分身\v19\artifacts\full-chain-semantic-fresh-v19-seal.json `
  --live --use-saved-key --chunk-size 10
```

上面的命令只记录本批历史入口。该批 fresh 的 marker 已消费，禁止重新执行。

一次性保护包括：

- dry-run 不读取 Key、不创建台账或 marker，也不发网络请求；
- live 前同时校验代码冻结、fresh 封存、开发集哈希、fresh 数据集哈希和模型别名；
- 在读取 Key 前原子占用一次性 marker；失败同样退役，不能删除 marker 后重跑；
- 语义裁判任一结构或质量门禁失败时立即停止，不进入完整证据链；
- 不自动重试，不保存 API Key、原始模型响应或来源全文。

## fresh 结果

| 指标 | 结果 |
| --- | ---: |
| 严格语义 verdict | 22/22 |
| 正确事实接纳 | 11/11 |
| 字段变异拒绝 | 11/11 |
| 字段变异命中预期字段 | 11/11 |
| 完整证据链最终判定 | 11/11 |
| 条件探针 | 6/6 |
| 误支持 | 0 |
| 漏支持 | 0 |
| grounding 问题 | 0 |
| 结构失败 | 0 |
| API 请求 | 3 |
| 实际结算 | ¥0.112016 |

三次请求全部为 `deepseek-v4-pro` 的结构有效且已结算请求，无待核对请求。

报告中 `full_chain.summary.deepseek_api_requests` 为 `0`，表示完整条件层复用了本次
严格语义裁判已经取得的 11 条缓存判断，**不表示整次 fresh 没有请求模型**。真实请求数
和结算额记录在顶层 `semantic_judge.request_count` 与
`ledger_summary.spent_cny`，分别为 3 和 `¥0.112016`。

## 文件与哈希

- 开发集 SHA-256：`420C7095A43594311A580D230E51D095A0B898B8A69227FE7EA790BBFC18BE87`
- fresh 数据集 SHA-256：`5E49AEC4E1E48A24F3C142312EF76E34480941F41BB030AA977D612881A41461`
- 代码冻结 SHA-256：`3F762395769FF5920BA7BC931A5F2C257421364CE6F5EF3702BA328752A0FFF4`
- fresh 封存 SHA-256：`C0B240321DAE01FC7B5453CE5CC53161DB4B5A6C37258147E91CE0D7EFA6836E`
- fresh 报告 SHA-256：`01DC85051C5D9F7B9B1340024981554D7C6765A149AA44FC617A1252B14591F3`
- marker SHA-256：`DFEAE180B304DA37F13B342A6250EAA449AC087AAD9F07C2BDCF0D374B3718C4`

fresh marker 已消费，题集永久退役。不得重跑、删除或改写 marker，也不得据本批结果
增加题号、宿舍关键词、固定答句、阈值或提示词特判。

## 结论边界

本批证明的是：严格逐字段语义判断接回完整合成画像证据链后，在预登记、封存的一次性
合成 fresh 上通过。它不证明真实画像资料充足、自然语言表达像本人、有限推断已通过或
生产支持层可以被替换。下一步仍需使用真实画像和本人留出题做独立评测。

