# 关系试衣间 v6：统一协商回合合同

更新日期：2026-12-19

v6 在新的隔离目录中把 v5 分离的“类型化叙事候选”和“协商结构帧”合并为一份封闭的回合候选。个人 Agent 一次输出 `claims`、`follow_up` 和 `turn`；主机先调用真实 `v38_protocol.review_candidate` 校验类型化声明，再校验协商结构，通过后才映射为 v4 公开表达。

本轮没有调用生成模型。候选由确定性离线提供器编写，证明的是统一合同、失败关闭和适配接线，不是模型已经会自主选择协商动作、公平提出条款或判断何时收敛。

## 统一回合合同

顶层必须恰好包含 `claims`、`follow_up` 和 `turn`：

```json
{
  "claims": [],
  "follow_up": null,
  "turn": {
    "topic": "power_strip_use",
    "kind": "proposal",
    "stance": "support",
    "reply_to": "expression-001",
    "ready_for_rules": true,
    "terms": {
      "title": "公共插线板学习时段与收线安排",
      "trigger": "工作日晚间公共桌只剩笔记本电脑充电时。",
      "action": "允许使用到23:00；23:00由最后使用者拔掉笔记本电源。",
      "exception": "多个设备同时充电须先询问。",
      "scope": "仅用于本轮宿舍模拟，不自动成为现实承诺。"
    }
  }
}
```

合同边界如下：

1. `claims` 与 `follow_up` 必须符合 v38，并先经过真实 `v38_protocol.review_candidate`。个人事实、有限推断、通用默认、未知和条件式未决继续沿用原来源与安全规则。
2. `turn` 必须恰好包含 `topic`、`kind`、`stance`、`reply_to`、`ready_for_rules` 和 `terms`，不能增加适配层专用字段。
3. `kind=proposal` 时，`claims` 中必须存在一项通过 v38 校验的 `proposal`，同时提供完整的结构化条款。其他回合不得携带 `proposal` 声明或条款。
4. 存在 `unknown_text`、`conditional_undecided` 或非空 `follow_up` 时，公开回合必须是 `question`、`ask`、`ready_for_rules=false`，且不能夹带条款；没有这些缺口时也不能伪装成追问。
5. 条款范围必须同时写明仅用于模拟且不自动成为现实承诺。完整的标题、触发、行动、例外和范围仍交给 v4 的模拟范围、公开行动和协调器来源门继续检查。
6. Agent 只收到公开事件与公开轨迹、自己的合成证据和本人明确允许本轮模拟使用的补充。引用对方证据、改写原话或把通用默认伪装成个人偏好会由 v38 失败关闭；临时补充只在本轮上下文生效。

## 新合成开发题

人物许与陆均为新合成角色，事件为“工作日晚间公共插线板”。许担心多个大功率充电器同时接入，陆需要给笔记本电脑充电到 `23:00`。

1. 许第一轮只引用自己资料的 `content`，表达过热顾虑，公开条件数为 `0`。
2. 陆引用自己的充电资料，并在同一份候选中提交通过 v38 校验的 `proposal` 与结构化插线板条款，公开条件数为 `0`。
3. 许第三轮明确引用自己的 `condition`，支持陆的提案，公开条件数才变为 `1`。

v4 在三轮后收敛。协调器从公开提议生成一条草案，只有双方分别确认后才按当前版本重演。轨迹保留每份原始统一候选、类型化渲染状态、来源引用、条件、表达式摘要和最终报告。

## 运行

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v6\run_demo.py'
```

输出：

- `artifacts/demo-v6-state.json`
- `artifacts/unified-turn-trace-v6.json`
- `artifacts/coordinator-report-v6.json`

专项测试：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\关系试衣间\v6\tests' -p 'test_*.py' -v
```

当前结果：v6 `11/11`、v4 `13/13`、v5 `9/9`、v38 `19/19`、主项目 `431/431`。完整离线脚本在禁止创建套接字的测试中运行，外部模型调用 `0`。

## 文件

| 文件 | 职责 |
| --- | --- |
| `turn_contract.py` | 统一候选提示、精确字段、v38 校验、未知门、提议与条款耦合校验 |
| `typed_turn_agent.py` | Owner 证据隔离、授权补充拼接、统一候选到 v4 表达的适配与审计轨迹 |
| `development_cases.py` | 许、陆和公共插线板三轮合成开发题 |
| `demo_v6.py` | 主动提议、参加同意、三轮协商、规则确认、重演和三份产物 |
| `run_demo.py` | 演示入口薄包装 |
| `tests/test_unified_turn_contract_v6.py` | v38 真校验、字段封闭、来源隔离、未知门、提议条款、临时补充和禁网回归 |

## 仍未完成

- 离线提供器不是生成模型；本轮没有读取真实画像、私人答案、保存 Key 或正式留出，也没有调用 DeepSeek 或其他外部模型。
- v38 校验类型化声明，但主机仍不能证明完整的 `RuleTerms` 与声明中的 `proposal` 在语义上等价、公平或没有遗漏。统一合同消除了两份独立输出，却没有替代独立语义复核和真人判断。
- 模型是否能稳定选择协商动作、引用条件、正确设置 `ready_for_rules`、克制重复并在适当时候停止，尚未通过真实生成验证。
- 当前仍是两位参与者、大学宿舍、单进程内存和本机合成演练；没有数据库、正式认证、远程多人、其他场景、现实承诺或阶段 D。
