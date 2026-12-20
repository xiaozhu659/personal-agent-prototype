# 关系试衣间 v21：受控 DeepSeek 表达适配器与冻结开发集

更新日期：2026-12-19

v21 是 v20 受控模型表达端口之后的隔离开发层。它完成了真实适配器代码、凭据延迟加载、独立费用台账、调用数与本轮费用硬上限、新开发集冻结和失败关闭。负责人随后明确授权本次使用保存的 DPAPI Key、`deepseek-flash`、最多 `8` 次并限定保守预留，**唯一一次真实小样已经完成并消费该授权**：

- 凭据来源为 `saved_dpapi`，只在 live 路径读取，Key 和 Authorization 头没有进入报告或台账；
- 实际生成与外部调用各 `8` 次，`8/8` 题通过严格 JSON、v38 与固定意图绑定，自动接纳 `8`、拒绝 `0`；
- 八次请求全部结算，费用增量 `¥0.019830`、台账预留 `¥0.000000`、待核对 `0`；
- 没有读取真实画像、私人答案、v24 至 v38 个人材料或正式留出。

这不是新的页面或完整时间线副本。v21 只新增适配器与运行器，继续使用 v20 的最小请求、严格原始 JSON 解析、v38 复核和固定意图合同。

## 默认关闭的真实客户端

`DeepSeekExpressionClient` 可被 `InjectedGenerativeExpressionProvider` 注入 v20 端口，但它默认关闭：

- 构造对象不读取凭据、不创建台账、不建立网络连接；
- `authorization` 必须等于 `V21_CONTROLLED_EXPRESSION_DEVELOPMENT` 才进入 live 路径；
- 这个标记是防误触发的程序门，不是对恶意本机代码的安全认证；真正的使用授权仍来自负责人单独、明确的本次调用许可；
- 只有 live 路径第一次获准调用时才延迟读取凭据；默认使用已保存 DPAPI，也可在离线测试中注入假读取器；
- CLI 不接受 Key 命令行参数；报告和台账不写 Key、Authorization 头、请求正文或响应正文。

凭据加载仍会在进程内存中形成 API Key 完成 TLS 请求。Python 字符串不提供可验证的零化保证；当前边界是不落项目文件、不进日志和审计，不是内存取证级保护。

## 单次调用的顺序

`expression_adapter.py` 对每个表达只允许一条顺序路径：

1. 未获明确 live 标记、达到调用次数或超过本轮预留时，在读取 Key 前停止。
2. 主机请求生成固定 `deepseek-flash`、`temperature=0`、`thinking disabled`、`max_tokens=700`、JSON object 的请求体；请求体上限 `32,768` 字节。
3. 用已有保守汇率、费率与双倍预留计算本次金额；读取只含费用元数据的累计台账库存；不足即停止。
4. 凭据通过本地格式校验后，才在独立台账中预留并标记发送。
5. 外部调用计数在真正尝试发送前加 `1`。运输失败、超时或响应无法解析为可信 envelope 时，请求标为待核对并锁定后续调用，不自动重试。
6. 响应必须模型为 `deepseek-flash`、usage 合法且 `finish_reason=stop`；否则结算为未核实或拒绝不完整输出。
7. 响应正文原样交回 v20 严格解析器；不剥离 Markdown、不提取隐藏 JSON、不要求模型重答。

适配器仍经过 v20 的 v38 主机复核和固定公开意图绑定。真实模型即使 JSON 合法，也只能得到 `inference_text` 表达候选；不能改行动、范围、承诺、证据或公开意图。

`external_model_calls` 是适配器在发送前自报并写入独立台账的尝试数。它比 v20 的普通注入夹具更强，因为网络代码、台账和计数在同一个受信任类中；但不是抓包或计费平台证明。台账只记录请求摘要、请求编号、预留/实际费用、token 数、状态和脱敏错误码。

## 冻结开发集

冻结文件：

`原型/实验/关系试衣间/v21/artifacts/development-freeze-v1.json`

工件 SHA-256：

`DBEAADE219DA64B7A0B9F5F462D7A9C86EC645637BB84CB20FB2ADCD73D25B3C`

冻结记录内部规范摘要：

`6f027b7e67dbc471d1f3b4c3eb2ccd4c455d453864f10e012e7e4a4aaa9f67c1`

八道 `V21E01` 至 `V21E08` 是全新合成表达开发控制，覆盖主动改约、说明影响、有限提议、拒绝选项、不可代理边界、处理自己的物品、带范围备选和观察既往模拟决定。每道题固定一位合成行动者的本人证据与一个 `simulation_only` 公开意图。案例集合规范摘要：

`1924bef109b80e577ea23ba5baa60bd7a38cf95f9d735e6a6c1bf5fe275d05d5`

冻结同时绑定 `14` 个源码文件的 SHA-256。修改适配器、开发题、运行器、v20 端口/复核合同或相关 v38/费用代码后，旧冻结会明确失败，必须建立新版本，不能静默覆盖。

计划最多 `8` 次请求，每次最多输出 `700` token。按现有保守汇率、费率和双倍预留计算，总预留上限为 `¥0.244386`。单轮程序硬上限为 `¥3.00`、最多 `24` 次；本次计划远低于硬上限。历史台账若存在未完成写入、待核对请求或异常格式，会保守累计并停止调用。

## 离线验证

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v21\run_development.py' plan
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v21\run_development.py' offline
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\关系试衣间\v21\tests' -p 'test_*.py' -v
```

离线复核为 `8/8`，外部模型调用 `0`。专项当前 `11/11`，全部运输器都是内存夹具，并在禁止创建套接字的条件下运行。验证包括：

- 新开发集隔离、计划上限与离线 v38 复核；
- 未授权时不读取 Key、预算或输出台账；
- 本轮或累计预算不足、达到调用数时在发送前停止；
- 假运输成功时写入脱敏审计，Key 和公开意图不进入台账/调用审计；
- 运输失败进入待核对且不重试，模型编号不符会锁定后续调用；
- 不完整结束即使 usage 已结算也被拒绝；
- 假运输可通过真实 v20 端口驱动完整 `20` 个行动时间线；
- 冻结写入不覆盖、案例篡改可检出；
- 假运输 live 运行器完成 `8/8`、输出不含 Key 或 Authorization 头，重复输出路径拒绝覆盖。

这些测试证明调用边界、记账和离线接线，不证明真实 DeepSeek 会遵守提示、不会产生误接纳，也不证明表达自然度。

## 已授权真实运行

负责人明确授权后，以下入口已经执行一次：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v21\run_development.py' live --authorization V21_CONTROLLED_EXPRESSION_DEVELOPMENT --use-saved-key --output "$env:LOCALAPPDATA\DormAgent\development\v21-expression-development\live-report-v1.json"
```

报告状态为 `completed`、模式为 `controlled_generative_execution`，处理 `8/8`，`accepted=8`、`rejected=0`，`generation_calls=8`、`external_model_calls=8`。八题 `V21E01` 至 `V21E08` 均为 `accepted=true`、`result_code=""`。报告位于仓库外：

`%LOCALAPPDATA%\DormAgent\development\v21-expression-development\live-report-v1.json`

报告大小 `12,749` 字节，SHA-256 为 `341DEB84F322A1A73FF741488005D8D4EA571AEECC5FD5EE44274BD1226D9136`。独立台账位于 `%LOCALAPPDATA%\DormAgent\v21_controlled_expression_budget_ledger.json`，八条调用均为 `settled`。调用前保守累计已用 `¥44.785154`、剩余 `¥55.214846`；调用后累计已用 `¥44.804984`、剩余 `¥55.195016`，历史两笔待核对保持原状。本次授权已使用，不得自动重跑、补跑或追加调用。

由于当前端口要求 `text` 逐字等于固定公开意图，模型只是在约束下复制意图并选择允许的证据编号；因此 `8/8` 只说明这批真实调用遵守了结构合同与 v38 固定意图绑定，不能评价自由措辞自然度、语义等价或本人相似度。若要让模型自由措辞，后续必须在新隔离版本单独设计可验证的语义保真合同，不能放宽固定意图门后就宣布等价。

## 文件

| 文件 | 职责 |
| --- | --- |
| `expression_adapter.py` | 受控 DeepSeek 客户端、延迟凭据、独立费用台账、单次尝试和脱敏审计 |
| `development_cases.py` | 八道全新合成表达开发题及结构检查 |
| `run_development.py` | 计划、冻结、离线复核、真实授权门与报告运行器 |
| `artifacts/development-freeze-v1.json` | 冻结案例、计划、源码摘要与总摘要 |
| `tests/test_expression_adapter_v21.py` | 假运输、预算、失败关闭、v20 集成、冻结和运行器专项 |

当前已有一次真实受控运行结果，但仍未实现或验证：自由措辞语义等价、独立模型语义裁判、本人相似度、真实自主多 Agent 协商、正式账号/TLS/生产运维。宿舍仍是唯一验证场景。
