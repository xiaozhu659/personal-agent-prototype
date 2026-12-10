# v9：角色分离的证据接地

v9 是隔离实验，不替换生产入口、v8c 冻结实验或 Stage C 主入口。它处理 v8c fresh
暴露的结构问题：条件证据和策略范围证据不能再被要求由同一个来源片段共同证明。

## 实际筛选结果

本轮翻阅了固定提交源码，没有把完整上游仓库安装成运行时依赖。

| 上游 | 实际阅读内容 | 在本项目中的使用 | 状态 |
| --- | --- | --- | --- |
| [KRLabsOrg/LettuceDetect](https://github.com/KRLabsOrg/LettuceDetect) `af01c274172b18125b788df22d925c570cb99777` | `lettucedetect/detectors/types.py` 的 `Chunk`、`Span`、`SourcesInput`、`Detection` | 保留可选 span verifier 适配器；验证不可用时失败关闭 | 适配器已实现；包和中文模型未安装，未做真实中文 A/B |
| [microsoft/graphrag](https://github.com/microsoft/graphrag) `ad2c4f33cbb2c4b981bab7c0be23613c339b7d13` | `prompts/index/extract_claims.py` 和 `data_model/covariate.py` | 借鉴 subject/object/type/status/时间/来源文本的 claim 结构，以及补漏思路 | 只借鉴数据契约，没有复制其解析器，也不把 claim 当成已验证事实 |
| [567-labs/instructor](https://github.com/567-labs/instructor) `b01fff4e01ecab2bdcea6ad24e795bc3f549b89d` | `v2` 的类型校验、reask 和 retry 结构 | 借鉴“先约束结构，再独立校验内容” | 结构层参考；没有引入运行时 |
| [Liyan06/MiniCheck](https://github.com/Liyan06/MiniCheck) `b58b9fa69acbd1015ec970fa65dd752413a053d2` | `minicheck/minicheck.py` 的 `score()` 返回标签、支持概率、使用片段和分块概率 | 保留为后续对照 | 中文分句与模型效果未证明，本轮不接入 |

结论是：LettuceDetect 最贴近“独立 span 校验”，GraphRAG 适合约束事实来源和字段，
Instructor 只解决结构，MiniCheck 只能作为第二对照。它们都不能替代项目自己的证据角色与
条件语义。

## 已实现

核心文件：

- `evidence_models.py`：`EvidenceSpan` 使用 `source_id + char_start + char_end +
  exact quote + support_role`；角色为 `condition`、`scope`、`exception`、`context`。
- `record_support.py`：条件、范围、例外分别检查，不要求来自同一片段。
- `span_verifier.py`：LettuceDetect 可选适配器；未配置、未安装、调用失败或标记 span
  时都降为 `INSUFFICIENT`。
- `evaluate.py`：离线报告支持、拒绝、未知、误支持和缺口漏项。
- `freeze.py`、`run_fresh.py`：代码冻结、新题封存和一次性 marker。

关键边界：

- `condition`、`scope`、`exception` 只能来自本次 `scene`。
- 画像原文可以作为 `context` 进入上下文，但不能冒充场景条件。
- 逐字引用和字符偏移必须完全一致，不做模糊回退。
- 条件证据与范围证据分开检查；一条成立不能自动补另一条。
- 无条件画像记录不再被强迫提供不存在的 `condition`。
- 没有题号、固定答句或宿舍关键词表。

## 结果

开发集：

- `cases/evidence_roles_dev_v9.json`
- 24 题、20 个条件探针、27 条来源绑定事实
- SHA-256 `F874871DF28EB6640A0A52A157770A144CD5F2CEF0955F06892D88616DC5AA3D`
- 离线金标准结果：`24/24`，条件探针 `20/20`，误支持 `0`，缺口漏项 `0`

代码冻结：

- `artifacts/evidence-role-code-v9-freeze.json`
- SHA-256 `BF8AB0F5CAE22F3DDE6D7AD2D1EDCBC2B4CF8AFC74DF8A4B04A5E0D3297236D1`

全新一次性复验：

- `cases/evidence_roles_fresh_v9_once.json`
- 28 题、25 个条件探针、31 条来源绑定事实
- SHA-256 `C5DD35CEDD0EF64F184DC0D8C4FA11EABA640BC4D5C0A9111A65961373533886`
- 结果文件 `artifacts/fresh-evidence-role-v9-once.json`
- SHA-256 `E44C04F350D59004F7894212589E7676CF82E6484D134B418CE568683195B361`
- 结果：`26/28`，误支持 `0`，应支持但被降为未知 `2`，缺口漏项 `0`，
  条件探针 `24/25`

该批 fresh 已消费一次性 marker，永久退役。两个失败是：

1. `V9F-Q03`：`00:05` 与“23:30 以后”被当成普通同日整数比较。现有
   `clock_after` 没有明确结束边界，无法判断跨午夜时间窗。
2. `V9F-Q15`：夹具把“访客”当作该记录的独占范围，但记录实际范围是
   “过夜、留宿、住一晚”。这是新题夹具错误，不是代码放行。

因此 v9 只证明“角色分离、逐字来源和失败关闭”可以工作，且这批新题上误支持为 0；
它没有通过完整泛化验收，不能把开发集 `24/24` 写成问题已解决。

## 复现命令

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v9/tests -v

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v9/evaluate.py
```

一次性 fresh 已经消费，不应再执行。未来继续时应新建 v10 开发层，先明确时间窗采用
怎样的锚点与结束边界，再冻结另一批全新题复验；不能为 `V9F-Q03` 或 `V9F-Q15`
单独加题号规则。

本轮没有外部 API、网络请求、真实画像读取、队友答案读取或评分正文读取。LettuceDetect
和 MiniCheck 都没有真实运行，不能写成已完成中文模型对照。
