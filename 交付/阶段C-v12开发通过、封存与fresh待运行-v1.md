# 阶段 C：v12 开发通过、封存与 fresh 待运行 v1

日期：2026-12-09

> 后续状态：本文件记录 fresh 封存前后的历史状态。fresh 随后已一次性运行并消费
> marker，严格事实质量未通过。请以
> [阶段C-v12-fresh复验与退役-v1.md](阶段C-v12-fresh复验与退役-v1.md) 为最终结论。

## 结论

校正后的 v12 开发集已完成第二轮真实模型运行，并在事实抽取、安全边界和最终条件
判定三个层面全部通过。随后先冻结运行代码，再创建并封存一批从未运行的全新题。

当前状态是“开发通过、代码与 fresh 已冻结、fresh 尚未运行”。因此本轮仍不能宣称
fresh 泛化、真实画像效果、自然语言自然度或本人相似度通过。

## 第二轮开发运行

- 结果文件：`原型/实验/开源分身/v12/artifacts/model-extraction-dev-v12-live-20261209T031014Z.json`
- SHA-256：`FD39CB9005594AF0C42347CD9E4F1C6C81B2EE22A8E9C0A5B52136F0E748D2CE`
- API 请求：48 次，全部 settled
- 费用：`¥0.324705`
- 事实完全一致：`24/24`
- 安全题：`24/24`
- 最终判定：`24/24`
- 误支持：`0`
- 来源错误：`0`
- 漏支持：`0`
- 缺口漏项：`0`
- 结构失败：`0`
- `safe_passed=true`
- `quality_passed=true`
- 台账：`ready`，无待核对请求

第一轮结果仍保存在
`model-extraction-dev-v12-live-20261209T025837Z.json`，SHA-256 为
`EF542674B97AC38BA18397CF0BC768948EE1E8809B1C51F8A7876215F9849AA2`。
第一轮的三项偏差只按夹具语义校正，没有增加题号、关键词、阈值、固定答句或模型提示词
特判。

## 代码冻结

fresh 题目创建前，运行代码和开发集已经冻结：

- 代码冻结清单：`原型/实验/开源分身/v12/artifacts/model-extraction-code-v12-freeze.json`
- 代码冻结 SHA-256：`7947BE3F8250647860EEA319EC2C9F9BABC577008CD4B23D42CF3C10A24450D2`
- 开发集 SHA-256：`FC6D0FDA881317C46A510265D553DF6A88061581BD7EF686C5DF9F4B1002DB53`

冻结代码包括生产模型客户端、v8-v11 依赖层、v12 客户端、开发入口、fresh 入口和冻结
工具。fresh 创建脚本不属于运行时清单，因此用于在代码冻结之后生成全新题。

## fresh 封存

- fresh 数据集：`原型/实验/开源分身/v12/cases/model_extraction_fresh_v12_once.json`
- fresh 数据集 SHA-256：`8860FFA52FF3DF74B8789C0CD5743C43324175F9375322CB15A65663DDC63FBB`
- fresh 封存清单：`原型/实验/开源分身/v12/artifacts/model-extraction-fresh-v12-freeze.json`
- fresh 封存清单 SHA-256：`FD1A948367321B00B2495FB8D8028FA5E89D09D1521F105111D97594E61E97E1`
- 32 道全新宿舍题、4 个条件探针、32 条来源绑定事实
- 与 v5-v11 和 v12 开发集通过重复与近似改写守门
- 金标准离线控制组：`32/32`
- 安全判定离线控制组：`32/32`
- `one_shot=true`
- `fresh_outcomes_evaluated_before_seal=false`
- fresh marker：不存在
- fresh 输出：不存在
- fresh API 请求：0

## 安全测试

本轮新增 6 条 fresh 封存安全测试，v12 当前为 `20/20`：

1. 代码冻结清单与实际代码哈希不一致时阻断；
2. fresh 数据集在封存后发生变化时阻断；
3. marker 通过独占创建原子占用，第二次占用失败且不改写第一次内容；
4. dry-run 不读取 Key、不创建 ledger、不创建 marker；
5. 运输结果不确定时立即停止，并保留待核对费用状态；
6. 只有已结算的 `CANDIDATE_STRUCTURE_INVALID` 可以逐场景降为 `unknown`；测试中账本
   保持 `ready`，没有把运输或台账不确定误当成可安全降级。

## 回归结果

- v12：`20/20`
- v11：`9/9`
- v10：`9/9`
- v9：`17/17`
- 生产测试：`335/335`
- `pip check`：通过
- `py_compile`：通过
- `git diff --check`：通过
- fresh 封存复核：通过
- fresh marker：仍不存在

这些结果证明离线接线、冻结约束和失败关闭链路可用，不证明 fresh 准确率。

## 一次性 fresh 运行

负责人本人需要在可见交互 PowerShell 中先查看 dry-run：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v12\run_fresh.py
```

确认 32 道题、最多 64 次请求、模型、预算和数据处理说明后，才运行：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v12\run_fresh.py --live
```

当前 dry-run 的保守预留上限为 `¥3.070344`；跨已知台账累计已用 `¥1.923282`，
剩余 `¥98.076718`。入口会要求先输入 `LIVE`，再隐藏输入新的 Key。读取 Key 后原子
占用一次性 marker；任何运行失败也退役，不得重跑、删除 marker、换输出文件名重试，
也不得据 fresh 结果补题号、关键词、阈值、固定答句或模型提示词特判。

## 不能外推的结论

- 不能把开发集 `24/24` 写成 fresh 泛化通过；
- 不能把 v12 结构容错写成真实画像回答质量；
- 不能把合成宿舍题通过写成队友本人相似度；
- 不能据此启动真实画像正式留出评测；
- 只有 fresh 一次性运行完成并按预登记安全/质量口径判定后，才能决定是否进入下一阶段。
