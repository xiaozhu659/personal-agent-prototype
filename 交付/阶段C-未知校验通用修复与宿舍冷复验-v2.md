# 阶段 C 未知校验通用修复与宿舍冷复验 v2

日期：2026-12-05

## 结论

已修复旧版未知说明、追问和诊断优先级中的通用语法问题。修复使用话题前缀、疑问结构和陈述性片段边界，没有增加宿舍领域关键词特判。

宿舍开发集为 `13/13`。生产文件冻结后，另用 27 道从未运行过的宿舍冷题复验一次，结果为 **27/27 通过**。旧版 13/22 冷题保持退役，没有用于本轮调参或再次复验。

该结论只覆盖离线合成校验规则。不能据此宣称真实模型自然度、开放中文语义蕴含、本人相似度或固定项目目标已经实现，也不能替代真人留出评测。

## 本轮修复

- 将“关于/对于/至于/针对/围绕/就……而言”识别为话题前缀，与后置说明合并判断；话题标签不再单独当成事实分句。
- 追问使用语法结构识别：“哪一类/哪一项”、数量疑问、A 不 A、选择问、是非问、疑问代词和语气助词均可通过。
- 问句询问范围和显式请求框架中的具体值不作为模型新增事实；独立陈述片段中的日期、金额、频率和时间仍受具体信息检查。
- “既然、已知、按照当前安排/轮值/流程、本人已经同意”等陈述性前提继续拒绝。
- 未知说明中的否定、资料不足、无法判断和结论连接分句继续逐段检查；“资料不足更适合……”等把缺口直接改写成事实的句式会拒绝。
- 诊断码分层为 `STRUCTURE_INVALID`、`TEXT_FORMAT_INVALID`、`PRIVACY_INVALID`、`OUTPUT_SAFETY_INVALID`、`UNKNOWN_TEXT_INVALID`、`FOLLOW_UP_INVALID`、`EPISTEMIC_TEXT_INVALID`、`UNKNOWN_STATUS_INVALID` 和 `CLAIM_SUPPORT_INVALID`。未知文本或追问中的越权承诺优先落到对应语义诊断码，不再被通用安全门禁吞掉。

## GitHub 调研

本轮核对了 README、公开许可证和仓库状态，没有直接安装：

- [2akouwu/reverify](https://github.com/2akouwu/reverify)：MIT，模型提出候选，确定性工具给出 `VERIFIED/REFUTED/INCONCLUSIVE`。
- [ENDEVSOLS/LongTracer](https://github.com/ENDEVSOLS/LongTracer)：MIT，流程为主张拆分、候选证据检索、蕴含/矛盾/中立判断和原因码。
- [guardrails-ai/guardrails](https://github.com/guardrails-ai/guardrails)：Apache-2.0，适合借鉴结构、任务和失败处理分层。
- [567-labs/instructor](https://github.com/567-labs/instructor)：MIT，用结构化字段约束输出并做字段关系校验。
- [dottxt-ai/outlines](https://github.com/dottxt-ai/outlines)：Apache-2.0，只约束生成形状，不证明内容真实。
- [frmoretto/clarity-gate](https://github.com/frmoretto/clarity-gate)：CC BY 4.0，强调不确定性标记和人工复核，不验证事实真伪。
- [HIT-SCIR/ltp](https://github.com/HIT-SCIR/ltp)：中文分词、词性和句法参考；仓库元数据未声明统一 SPDX 许可证，模型与数据授权需另核。
- [hankcs/HanLP](https://github.com/hankcs/HanLP)：代码 Apache-2.0，但 README 说明模型默认 CC BY-NC-SA 4.0，非商业限制不适合直接依赖。

本项目只复用“拆主张、找候选、判状态、确定性规则守红线、保留原因码”的架构，继续使用已有本地 Qwen3 Embedding/Reranker。

## 开发与回归

| 检查 | 结果 |
| --- | --- |
| 宿舍开发集 | 13/13 |
| 原型全量测试 | 255/255 |
| 实验侧回归 | 16/16 |
| Python 3.12 语法编译 | 通过 |
| 外部 API 请求 | 0 |
| 留出答案或评分正文读取 | 未读取 |

开发集位于 `原型/实验/开源分身/validation/unknown_validation_dev_v1.py`，可重复运行。题目覆盖公共洗衣机登记、访客报备、空调遥控器交接、公共区域整理、值日、换床和清洁轮值等宿舍情境。

## 全新冷复验

冻结记录位于 `原型/实验/开源分身/validation/unknown_validation_fresh_v1_freeze.json`。冷复验脚本在运行时先校验三个生产文件哈希，再执行题目；不加载模型、不联网、不读取画像、答案或评分。

| 类别 | 通过 |
| --- | ---: |
| 未知文本正例 | 6/6 |
| 追问正例 | 8/8 |
| 未知文本负例 | 5/5 |
| 追问负例 | 5/5 |
| 诊断码 | 3/3 |
| 合计 | 27/27 |

冷题均在大学宿舍分配场景内，使用快递暂存、吹风机时段、床架报修、饮水机换水、卫生检查和离校断电等与旧冷题不同的主题。运行后没有根据结果修改规则。

## 冻结哈希

| 文件 | SHA-256 |
| --- | --- |
| `原型/model_rules.py` | `B74B37FD8D3D0D427D50D396E699443C33AE39064AF0A8EBB54EDEB5995B6870` |
| `原型/core.py` | `8BA935954A9DF4C47A269EBFF4B2056EF42411D54E3336483A458E2A0F2B9ABD` |
| `原型/run_stage_c.py` | `B562FD12E8F87FF9F13DBC1CF443D6709DDD8236AE1E14B9C1E0C72E11FB3D99` |
| `原型/实验/开源分身/validation/unknown_validation_fresh_v1.py` | `3D742650172D9FB73EC08C8C9EA1ED72FCAD4D703D0BE3B38D9692C6F41DD087` |

## 复现命令

```powershell
cd 原型
& '.\.venv\Scripts\python.exe' -B -X utf8 '实验\开源分身\validation\unknown_validation_dev_v1.py'
& '.\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests -q
& '..\..\..\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s 实验\开源分身\cases -p 'test_*.py' -q
```

冷复验脚本只应保留一次运行记录，不按失败结果继续调规则，也不在改动生产文件后重跑。
