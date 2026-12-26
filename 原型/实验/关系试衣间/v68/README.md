# 关系试衣间 v68：人工分支的授权准备门

v68 只做一件事：把负责人通过 v67 页面亲手提交并封存的一条离线反事实分支，编译成一份绑定范围、条件和预算的**不可执行授权建议**。它没有真实运行入口，不读取保存的 Key，不访问网络，也不写正式归档。

这一步不是新的模型实验。v67 子分支的真实模型调用仍然是 `0`，v68 的准备动作也是 `0`。建议里的模型、请求数、预留和硬上限只是未来另行决策的对象，不是授权或账单。

## 当前入口

在 `原型/实验/关系试衣间/` 目录运行：

```powershell
python v68\run_v68.py status
```

冻结和首次验收时，本机默认 v67 分支库为空，状态为 `branch_count=0`。负责人后来通过页面实际提交了一条分支，当前状态为 `branch_count=1`、`sealed_offline_branch_count=1`、`real_authorization_granted=false`、`saved_key_read=false`、`live_command_available=false`。状态命令不替负责人创建分支，也不自动选择分支。

负责人在 `http://127.0.0.1:8802/` 亲手提交一条条件后，准备命令必须显式给出该分支编号：

```powershell
python v68\run_v68.py prepare --branch-id V67BR-XXXXXXXXXXXX
```

可加 `--output 某路径.json` 把建议写入一个新文件；已有文件不会被覆盖。没有 `--branch-id` 时返回 `BRANCH_ID_REQUIRED`。命令没有 `live` 子命令。

## 已提交分支与已生成建议

负责人已通过 `http://127.0.0.1:8802/` 提交分支 `V67BR-2526DD4C4EDC`。封存记录为 `change.actor=human_operator`、`change.user_supplied=true`，只修改一项公开模拟条件：

> 共享提醒板只记录双方已经同意公开的复习备忘，不把任何人的私人安排写上去。

该分支继续标注为离线假运输，`real_model_output=false`、`real_model_calls=0`；它复用了 `8` 次夹具请求，新条件进入林乔的提议气泡和最终模拟安排，闻舟的夹具接受句没有变化。

v68 已显式指定该编号并生成不可执行建议 `artifacts/human-branch-proposal-2526dd4c4edc-v1.json`，文件 `3,557` 字节、SHA-256 `c932f4d6529e81fd38f0a97599a76d7fb1ce90294037b98890e9ef1b07bfdb48`，建议内部摘要 `35a3ed1016c92da0615fe8aaf01e667fb396d27e56b575c79fac0ed1859ae3f2`。建议仍为 `real_authorization_granted=false`、`execution_allowed=false`、`live_runner_available=false`，没有因生成建议而获得真实调用授权。

## 什么分支能进入准备

- 分支必须来自冻结的 v67 追加库，分支摘要、记录哈希、父案例摘要与提议前检查点全部核验。
- 只接受 v67 页面提交时记为 `change.actor=human_operator`、`change.user_supplied=true` 的分支。离线样例文件和命令行示例分支会被拒绝。
- 只允许修改一项公开模拟条件；原条件、修改范围、人物私人状态未变和父子血缘必须全部匹配。
- v67 冻结文件、内部摘要、全部已登记源码与产物摘要必须匹配；其依赖的 v65 冻结也必须匹配源码和运行计划。任一漂移均在准备前失败关闭。
- 这里的 `human_operator` 是本机页面提交时写下的来源记录，不是实名认证或密码学身份证明。它证明的是这条本机记录经过页面来源标记，不能替代负责人本人复核。

## 建议绑定什么

建议绑定所选 v67 分支摘要、负责人填写的公开条件及其摘要、`V65LIVE-COND` 父案例摘要、`before:life-entry-0002` 检查点，以及以下未来范围：

- 模型固定为 `deepseek-flash`，只运行这一个单日合成反事实分支。
- 最多 `4` 个决定、四个端口各 `4` 次，共最多 `16` 次外部模型请求。
- 保守预留 `¥7.129728`，程序硬上限 `¥8.00`；两者都不是实际账单。
- 不自动重试、不修字重写、不扩案；任一步失败即关闭这次未来运行。
- 接受、反提议、拒绝、边界、暂缓或退出都不预设，不能要求模型为了演示效果改变选择。
- 不包含真实画像、正式留出或独立裁判。

建议会明确写入 `real_authorization_granted=false`、`live_runner_available=false`、`execution_allowed=false`。`V68_REAL_COUNTERFACTUAL_BRANCH_ONE_CASE` 只是为未来独立决策保留的标记，当前不能使用。

## 为什么仍然不可执行

v68 没有真实运输、凭据加载器、账本写入或 live 命令。它只证明一条分支已经足够明确，可以把“如果将来批准，究竟批准什么”写成可核验建议。即使负责人之后批准这个范围，也仍需先单独建设、测试并冻结一个默认关闭的真实分支运行器，再对该运行器做一次独立授权；本目录不能直接发起 API 调用。

负责人已对这条分支回复“符合预期”，v68 将结论记录在 `artifacts/human-branch-review-v1.json`：认可离线父子差异，没有报告严重担忧，可继续离线建设，但 `live_authorization_granted=false`。v69 已在审阅后建成默认关闭运行器；该审阅记录仍不等于真实 API 授权。

## 验证

- v68 专项 `8/8`：仅人工分支可准备、缺失或错误来源被拒绝、条件与血缘精确绑定、v65/v67 依赖哈希绑定、预算和范围固定、未指定分支编号失败关闭、篡改库不能进入准备、没有 live 或凭据入口。
- `__init__.py`、`preparation.py`、`run_v68.py`、`tests/test_v68.py` 通过 `py_compile`。
- 冻结时生产默认状态只读检查为 `branch_count=0`；不带 `--branch-id` 的准备命令返回 `BRANCH_ID_REQUIRED`。专项测试分支只存在于临时目录，没有为了代码验收向默认分支库写入内容；现有 `1` 条来自负责人之后通过页面实际提交。
- 本轮真实模型调用 `0`、保存 Key 读取 `0`、网络请求 `0`、费用增量 `¥0`；正式归档、人工审阅库、v67 冻结与分支库内容未因本层改写。

## 冻结

`artifacts/development-freeze-v1.json` 为 `3,245` 字节，文件 SHA-256 为 `90179e7b45e39c0fb22af6322344b1883d24edf3387ee0349c41dee41d207dae`，内部摘要为 `a58c9936cb59adffdd66f1d68dc881c35076a9602569dc34cd777c1b0e96a48d`。它绑定本目录的 Python 源码与专项、离线验证产物，并记录 v65 与 v67 冻结的文件摘要和内部摘要。冻结后任何源码或依赖漂移都会使准备门失败关闭。

当前准确状态是“负责人已提交 `1` 条页面人工分支并回复‘符合预期’，v68 已记录审阅结论并生成精确绑定的不可执行授权建议；随后 v69 建成默认关闭真实运行器，但真实授权仍为 `false`，真实模型调用 `0`、费用增量 `¥0`”。
