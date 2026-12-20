# 关系试衣间 v50：条件原文来源校验与真实单案上限失败

v50 在全新隔离目录中接续 v49 的零 API 诊断。它针对两类问题分别加约束：生成模型不能在提议里补写“先确认可用”等没有来源的条件；同模型复核不能把合同要求采用的公开场景资源误判成虚构。

本轮没有修改 v0 至 v49 的源码、冻结、台账或真实证据。负责人已经授权使用保存凭据持续做节省的真实调用；v50 只执行一次单案，授权已消费，不因失败补跑。**“真实模型自主决策约 20%”不是目标百分比**；v50 记录的是失败关闭与原因收敛，不把提高比例当验收。

## 实现

- `condition_grounding.py` 在决策生成后、复核 API 前检查非空 `terms.conditions`。每项必须能在当前行动者已确认事实、自己的公开摘要/问题/边界/条件，或公开场景简介中逐字找到来源；无来源附加条件以 `DECISION_CONDITION_UNGROUNDED` 失败关闭。
- 空条件不需要虚构引用，按 v41 合同正常进入复核。校验器只检查来源，不替模型修改、删减或重写条件。
- 复核提示同时写入本案权威公开场景的 `resource`、`requested_effects` 与 `public_brief`。采用合同规定的场景值属于有来源复述；没有来源的使用条件仍须拒绝。
- 复核器仍是同模型二次调用，不是独立裁判。主机进展阈值、严格解析、失败即停和不自动重试保持原强度。

## 离线验收

- 专项测试 `14/14`。
- 注入演练形成 `7` 个决定、`7` 条表达，记录 `28` 次假调用；它们只证明合同、拒绝分支和接线。
- 冻结 `artifacts/development-freeze-v1.json` 为 `5,857` 字节，文件 SHA-256 `8A19B8E1EDB7BD769B58EE9EF49024C8C118ABCB8127BDF45914895F522C4A25`，内部摘要 `8760e3116a96dd2ec2f742a108bd21d0b70fd07380dbbc5dda2d20d81fcb42fc`。
- 注入演练 `artifacts/injected-rehearsal-v1.json` 为 `32,835` 字节，SHA-256 `0C94AA1CBF1434B6BEB8996D00990D4A48DEEF11994720FC7308761390256166`。

## 唯一真实运行

运行位于仓库外 `%LOCALAPPDATA%\DormAgent\development\v50-condition-grounded-one-case\run-1`，编号 `d0e8e2e4901a83caed1646cf8c1a0ab0`。

- 固定 `deepseek-flash`，决策生成 `8` 次、复核 `8` 次，共 `16` 次真实请求；实际结算 `¥0.217026`。
- `8` 个候选的条件均为空并通过主机预检，`8/8` 进入同模型复核并获接纳；这只说明有来源条件约束没有误杀这些空条件候选。
- 模型在两轮明确答复阶段仍继续输出 `counterpropose`，交付行动统计为 `propose 3 / counterpropose 5`，其中 `2` 个越出当轮允许集合，主机未把这些行动写入最终生活报告。
- 第 `8` 次生成请求耗尽决策调用额度后，旧路径异常结束，状态 `stopped`、致命码 `V50_DECISION_CAP_REACHED`。顶层 `accepted_decisions=null`、`host_committed_decisions=null`、`archive=null`、`real_case_completed=false`，没有 `V50LIVE-A`，表达调用 `0` 次。
- 质量观察器在缺少最终生活报告时的回落计数不能当成主机接纳数，自动结论仍是 `not_assessed_human_review_required`。

仓库外公开报告 `live-report-v1.json` 为 `30,018` 字节，SHA-256 `5E2C2721D53113AE31ECF6996ABEF095F45F401CE546A338057774C15B3F3DA5`；DPAPI 证据 `live-evidence-v1.dpapi` 为 `18,134` 字节，SHA-256 `943BC3EC5E94962AD3DD7CE3FF0F7B63F99615141EEEB40B62242407701373F4`，保存 `16` 条真实响应，`plaintext_exported=false`。本次未在真实运行中解密或导出候选明文；公开文档不含候选正文、Key 或 `Authorization`。

## 暴露的问题与下一步

v50 解决了“条件无来源却进入公开决定”的风险，但还暴露两个产品缺口：系统指导已经收窄行动，实际请求的 `allowed_actions` 与输出枚举却仍列九类；达到请求上限时异常退出会丢掉此前已经完成的时间线。v51 因此只做这两项隔离修订，不修改 v50 证据。

## 边界

- “真实模型自主决策约 20%”是历史界面观察，不是目标、KPI 或验收线；不为提高百分比放宽 schema、机器码、来源、隐私、边界或复核。
- v50 没有形成可交付真实案例，不能写成“已经完成真实链路”。
- `14/14`、注入演练和模型复核通过都不能替代负责人对行动、边界与自然度的人工评价。
