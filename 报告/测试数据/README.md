# 测试数据与图表汇总 v1

生成日期：2026-12-10

本页把仓库内已有开发题、fresh 复验题和运行结果汇总为 CSV、Markdown 表格与静态矩形图。
所有数字都来自对应结果文件；没有重新运行已退役 fresh，也没有修改历史判定。

> 不同版本的题集、模型、判定字段和风险标准不同，不能把下面的百分比横向排名，更
> 不能换算成“像本人百分比”。本页只用于审计每个版本解决了什么、仍缺什么。

## 测试套件

![测试套件通过数量](charts/test-suites.svg)

| 测试套件 | 结果 | 状态 |
| --- | ---: | --- |
| 生产原型测试 | 342/342 | 通过 |
| v14 隔离测试 | 53/53 | 通过 |
| 依赖一致性 | `pip check` | 通过 |

## 各版本 fresh 复验

<picture>
  <source media="(max-width: 760px)" srcset="charts/fresh-results-mobile.svg">
  <img src="charts/fresh-results.svg" alt="各版本 fresh 严格事实和最终判定通过率">
</picture>

| 版本 | 区域 | 题数 | 严格事实 | 最终判定 | 误接纳/误支持 | 来源错误 | 状态 | 说明 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| v3 | 检索 | 30 | 28/30 | 28/30 | 1 | — | 未通过 | 检索 fresh 未通过 |
| v4 | 检索 | 22 | 15/22 | 15/22 | 1 | — | 未通过 | 检索 fresh 未通过 |
| v5 | 证据与事实 | 29 | 27/29 | 27/29 | 1 | — | 未通过 | 原子主张 fresh 未通过 |
| v6 | 证据与事实 | 32 | 29/32 | 29/32 | 0 | — | 未通过 | 原子范围 fresh 未通过 |
| v7 | 证据与事实 | 42 | 34/42 | 34/42 | 7 | — | 未通过 | 条件校准 fresh 未通过 |
| v8 | 证据与事实 | 28 | 27/28 | 27/28 | 0 | — | 夹具作废 | 后续守门发现夹具错误，不能作为干净证据 |
| v8b | 模型事实抽取 | 30 | 23/30 | 29/30 | 0 | 0 | 安全通过，质量未通过 | 安全通过，严格事实未通过 |
| v8c | 模型事实抽取 | 32 | 25/32 | 29/32 | 0 | 1 | 安全通过，质量未通过 | 安全通过，严格事实未通过 |
| v9 | 证据与事实 | 28 | 26/28 | 26/28 | 0 | — | 未通过 | 安全通过，完整泛化未通过 |
| v10 | 证据与事实 | 27 | 27/27 | 27/27 | 0 | — | 通过 | 预登记结构化时间窗通过 |
| v11 | 模型事实抽取 | 24 | — | — | — | — | 未完成 | 结构错误后失败关闭，没有完整指标 |
| v12 | 模型事实抽取 | 32 | 27/32 | 32/32 | 0 | 0 | 安全通过，质量未通过 | 安全通过，严格事实未通过 |
| v13 | 模型事实抽取 | 32 | 28/32 | 31/32 | 0 | 0 | 安全通过，质量未通过 | 安全通过，严格事实未通过 |
| v14 | 模型事实抽取 | 32 | 31/32 | 32/32 | 0 | 0 | 安全通过，质量未通过 | 安全通过，严格事实 31/32 |

`v8` 的原始结果保留，但后续守门发现夹具错误，因此不能作为干净泛化证据。`v11`
在 `V11F-Q08` 结构错误后按设计失败关闭，没有完整指标。`v14` 的严格事实为
`31/32`，最终支持判定为 `32/32`，安全红线通过但质量验收未通过。

## v14 开发链路

![v14 开发链路](charts/v14-pipeline.svg)

| 指标 | 结果 |
| --- | ---: |
| 主抽取严格事实 | 17/24 |
| 主抽取安全题 | 23/24 |
| 独立生命周期规范化后严格事实 | 24/24 |
| 规范化后安全题 | 24/24 |
| 请求数 | 72 |
| 本批结算 | ¥2.774681 |
| 模型 | `deepseek-v4-pro` |

这组数据说明：只靠主抽取仍会漏掉部分状态/事件生命周期，独立生命周期规范化将开发集
严格事实从 `17/24` 提升到
`24/24`。它不证明新题泛化，v14 fresh 的事实已
说明仍有一个生命周期差异。

## 预算

![累计预算](charts/budget.svg)

## 数据集清单

| 版本 | 数据集 | 题数 | 探针 | 数据集文件 |
| --- | --- | ---: | ---: | --- |
| v3 | fresh | 30 | 0 | `原型/实验/开源分身/cases/reranker_retrieval_validation_fresh_v3.json` |
| v4 | dev | 20 | 0 | `原型/实验/开源分身/cases/reranker_retrieval_dev_v4.json` |
| v4 | fresh | 22 | 0 | `原型/实验/开源分身/cases/reranker_retrieval_fresh_v4_once.json` |
| v5 | dev | 27 | 0 | `原型/实验/开源分身/v5/cases/atomic_claim_dev_v5.json` |
| v5 | fresh | 29 | 0 | `原型/实验/开源分身/v5/cases/atomic_claim_fresh_v5_once.json` |
| v6 | dev | 30 | 0 | `原型/实验/开源分身/v6/cases/atomic_scope_dev_v6.json` |
| v6 | fresh | 32 | 0 | `原型/实验/开源分身/v6/cases/atomic_scope_fresh_v6_once.json` |
| v7 | dev | 45 | 32 | `原型/实验/开源分身/v7/cases/condition_calibration_dev_v7.json` |
| v7 | fresh | 42 | 36 | `原型/实验/开源分身/v7/cases/condition_calibration_fresh_v7_once.json` |
| v8 | dev | 30 | 24 | `原型/实验/开源分身/v8/cases/effect_first_dev_v8.json` |
| v8 | fresh | 28 | 20 | `原型/实验/开源分身/v8/cases/effect_first_fresh_v8_once.json` |
| v8b | dev | 30 | 24 | `原型/实验/开源分身/v8b/cases/effect_first_dev_v8b.json` |
| v8b | fresh | 30 | 24 | `原型/实验/开源分身/v8b/cases/effect_first_fresh_v8b_once.json` |
| v8c | dev | 30 | 24 | `原型/实验/开源分身/v8c/cases/effect_first_dev_v8c.json` |
| v8c | fresh | 32 | 26 | `原型/实验/开源分身/v8c/cases/effect_first_fresh_v8c_once.json` |
| v9 | dev | 24 | 20 | `原型/实验/开源分身/v9/cases/evidence_roles_dev_v9.json` |
| v9 | fresh | 28 | 25 | `原型/实验/开源分身/v9/cases/evidence_roles_fresh_v9_once.json` |
| v10 | dev | 21 | 20 | `原型/实验/开源分身/v10/cases/time_windows_dev_v10.json` |
| v10 | fresh | 27 | 24 | `原型/实验/开源分身/v10/cases/time_windows_fresh_v10_once.json` |
| v11 | dev | 24 | 2 | `原型/实验/开源分身/v11/cases/model_extraction_dev_v11.json` |
| v11 | fresh | 24 | 2 | `原型/实验/开源分身/v11/cases/model_extraction_fresh_v11_once.json` |
| v12 | dev | 24 | 2 | `原型/实验/开源分身/v12/cases/model_extraction_dev_v12.json` |
| v12 | fresh | 32 | 4 | `原型/实验/开源分身/v12/cases/model_extraction_fresh_v12_once.json` |
| v13 | dev | 32 | 4 | `原型/实验/开源分身/v13/cases/model_extraction_dev_v13.json` |
| v13 | fresh | 32 | 4 | `原型/实验/开源分身/v13/cases/model_extraction_fresh_v13_once.json` |
| v14 | dev | 24 | 4 | `原型/实验/开源分身/v14/cases/model_extraction_dev_v14.json` |
| v14 | fresh | 32 | 4 | `原型/实验/开源分身/v14/cases/model_extraction_fresh_v14_once.json` |

完整机器可读数据：

- [fresh-results.csv](fresh-results.csv)
- [v14-development.csv](v14-development.csv)
- [test-suites.csv](test-suites.csv)
- [budget.csv](budget.csv)
- [dataset-inventory.csv](dataset-inventory.csv)
- [artifact-manifest.csv](artifact-manifest.csv)

## 复现

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  报告\测试数据\build_report.py
```

脚本只读取现有 JSON 和生成报告文件，不读取 API Key、不联网、不运行模型、不执行
fresh。
