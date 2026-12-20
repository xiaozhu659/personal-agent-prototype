# v40 失败候选的本机只读字段诊断

更新日期：2026-12-20

本目录只回答一个问题：已经被严格解析器拒绝的 v40 真实候选，具体触发 `DECISION_TEXT_INVALID` 的字段是什么。它不修字、不重放、不把候选交给模型或主机执行，也不修改 v40 的源码、冻结、报告、台账或仓库外证据。

## 授权与数据边界

负责人回复“那就继续吧”所授权的是：在本机内存中只读打开 v40 已存在的 DPAPI 证据，定位失败字段并据此继续离线修订 v41。该许可不包含任何新的模型请求。

- 精确标记：`V40_LOCAL_READ_ONLY_DIAGNOSIS`。
- 真实模型调用：`0`；费用增量：`¥0`。
- 未读取或输出保存的 API Key、`Bearer`、`Authorization`。
- 候选与复核原文只由既有 `v40/decision_evidence_vault.py` 在当前 Windows 用户进程内解密。
- 报告只含字段名、JSON 类型、固定解析码、计数和校验布尔值；不序列化候选正文，也不把明文写入仓库或新文件。
- v40 密文库只读前后 SHA-256 相同：`e714f21d7278787aa4f4fb78ef41135656fcdc9d20e9ed0b20dc1847affc7cea`，大小 `2,118` 字节。

## 实际诊断结果

脱敏报告位于 `artifacts/diagnosis-v1.json`，大小 `2,910` 字节，文件 SHA-256 `90ee620d9396b559efbc23442616f6290dc80efc2503c158cd1be154ec330905`。

- 证据冻结摘要与 v40 烟雾冻结一致；尝试 `1` 条，阶段 `candidate_parse`，结果码 `DECISION_TEXT_INVALID`。
- 生成原文捕获有效：`532` 字节，捕获摘要、字节数和原文相符；报告本身不含原文。
- 顶层是含完整 `12` 个预期键的 JSON 对象，缺失键 `0`、额外键 `0`。
- `action` 是封闭集合内的 `ask`；`question`、`topic`、`reason_code`、`actor_id`、`schema` 为字符串，`basis` 为数组，`trial_ready` 为布尔值。四类条件可空字段中 `reply_to/terms/boundary` 为 `null`、`question` 为矩阵要求的字符串；不在可空集合内、始终必填的 `public_summary` 反而是 `null`。
- 唯一失败字段与类型：`public_summary` 存在但为 JSON `null`。解析器的固定映射结果是 `DECISION_TEXT_INVALID / PUBLIC_SUMMARY_REQUIRED_TEXT`。
- 仅在进程内做的单字段反事实检查：把该字段替换为合法类型占位文本，其余字段、值和顺序不变；严格解析通过，随后未修改的 v33 主机校验也通过。占位文本不落盘、不进入报告、不发送模型，也不写回证据。

这能准确定位本次唯一阻塞字段为 `public_summary=null`，也能说明它不是 `basis` 形状、长度、Unicode 控制字符或空白问题。反事实检查只用于隔离变量，不是修复真实候选、重放真实模型输出或证明任何后续真实运行一定成功。

## 运行与校验

```powershell
python 原型/实验/关系试衣间/v40-diagnostic/diagnose_v40.py `
  --authorization V40_LOCAL_READ_ONLY_DIAGNOSIS `
  --output 原型/实验/关系试衣间/v40-diagnostic/artifacts/diagnosis-v1.json
```

`--output` 使用独占创建，不覆盖已有报告；不提供该参数时，安全报告只打印到标准输出。错误授权会在读取或解密证据前返回 `DIAGNOSIS_AUTHORIZATION_REQUIRED`。

专项 `tests/test_diagnose_v40.py` 为 `6/6`，两个 Python 文件通过 `py_compile`。测试只使用进程内假密文和临时合成证据，不读取真实 DPAPI 库；覆盖错误授权不读库、冻结错配、密文捕获摘要篡改、缺失原文安全返回、报告字段白名单、哨兵正文不进入报告，以及反事实检查不改变原证据字节。

## 对 v41 的直接输入

v41 据此在模型可见输出合同和系统提示中明确：`schema/actor_id/action/topic/reason_code/trial_ready/basis/public_summary` 八项在所有行动中始终必填且不得为 `null`，尤其 `public_summary` 必须是符合严格文本规则的非空字符串；只有 `reply_to/terms/question/boundary` 可按九类行动矩阵为 `null`。严格解析器、模型复核与 v33 主机均未放宽，`ask` 的 `public_summary=null` 继续失败关闭。

该诊断本身没有产生 API 授权，诊断完成时 v41 真实调用仍为 `0`。负责人随后另行明确授权唯一一次 v41 单行动真实烟雾；该真实运行已生成 `1`、复核 `1`、自动接纳 `1/1`、主机行动 `ask`，实际结算 `¥0.020601`，授权已消费，详见 [v41 单行动真实烟雾交付](../../../../交付/阶段C-关系试衣间v41单行动真实烟雾-v1.md)。本诊断没有因后续真实运行重读或修改。
