# 阶段 C 自然语言答复协议离线返修交付说明 v0.2

## 1. 完成与改动文件

- `原型/model_rules.py`：推断片段逐主张增加保守相关性检查。对原问题、该主张和同一条被引依据分别提取经少量既有改写归一化后的 2–3 字词组，要求三者共享至少一个非通用词组；缺少可核对关联时拒绝整份候选。unknown 片段逐句检查资料不足/未确认标记，并拒绝未处于疑问或不确定范围内的常见肯定偏好、选择和行动主张。
- `原型/core.py`：将原问题传入普通点 4 与阶段 C 的共同校验器；提示规则要求推断回应原问题并关联同一条实际依据，也要求 unknown 每句说明未知。原有状态、调用门禁、回退答复和阶段 C 空依据路径未改。
- `原型/deepseek_client.py`：同步点 4 提示规则；JSON 字段与 `point4-segments-v1` 协议版本保持不变。
- `原型/tests/test_natural_language_protocol.py`：新增集成回归，覆盖无关推断回退、unknown 事实断言被后续“不足”文字掩盖，以及同句拼接变体；断言适配器调用数、状态和候选原文不进入答复。原有相关有限推断测试继续验证模型表述实际采用。
- `原型/README.md`：说明新增检查方式和能力局限。
- 新增本交付说明。

协议字段仍为 `segments` 和 `follow_up`；每段仍为 `text`、`status`、`evidence_ids`、`uncertainty`。没有引入兼容格式或第三方库。

## 2. 问题与行为结果

- **无关推断反例：**虚构问题为“宿舍关灯时间怎么商量？”，确认依据为“本人希望先商量宿舍关灯时间”，候选主张为“本人可能喜欢打篮球。”。修订前新增集成测试在 Python 3.12.10 下复现为“模型通过”，且候选文字出现在答复中。修订后候选因没有与问题及同一条依据共同的可核对主题锚点而整份回退；适配器实际调用一次（点 4），状态为“调用后回退”，用户答复等于本机回退答复，候选原文不出现。
- **unknown 事实断言反例：**阶段 C 空依据候选为“本人喜欢靠窗床位。现有资料不足。”，另测同一句拼接的虚构变体。修订前新增集成测试复现为“模型通过”。修订后按句/主张检查拒绝候选；甲乙各发生一次 FakeAdapter 点 4 调用，两个结果均为“调用后回退”，两份答复都不含候选原文。没有自动重试。空依据 unknown 通过时仍由阶段 C 本机未知答复呈现。
- **有效有限推断：**保留既有合成正例：确认依据为“本人希望先商量宿舍关灯时间”，问题涉及室友作息不同时如何协调，模型候选表达先沟通作息、再商量关灯时间。两套 Python 下均为一次点 4 调用、状态“模型通过”，实际显示模型候选文字和本机推断/不确定性标注。
- **修订前复现：**加入两项集成反例后、实现修改前，在 Python 3.12.10 运行 `test_natural_language_protocol`，14 项中 2 项失败，分别对应无关推断和 unknown 事实断言被接受；该次审计计数全为 0，退出码为 1。实现后相同模块 14/14 通过。

## 3. 校验边界与未完成事项

推断相关性检查是保守的词面筛查：每条推断主张必须和原问题、同一条引用依据共享非通用的 2–3 字词组。它能拦截没有共同主题锚点的主张，包括本轮无关推断反例；它不能证明这些词组之间存在语义蕴含。主张若同时重复问题词组却夹带无关意思，仍可能通过；未收录的同义改写也可能被拒绝。结构及主题锚点通过不表示推断真实或合理。

unknown 检查要求每个句子含明确未知标记，并检查一组有限的常见肯定偏好、选择和行动谓词及其紧邻不确定范围。它能拦截本轮两个“事实断言 + 资料不足”合成变体；它不是中文通用语法或事实断言识别器，未覆盖的句式仍可能遗漏。自由文本的开放语义风险尚未消除。

未运行真实 DeepSeek 或任何外部 API；没有读取、寻找或使用 API Key，没有队友作答或评分。真实模型自然度、推断准确性、语义蕴含、本人相似度及真人评分均未验证。GitHub 上游源码和许可证没有核查；本轮按离线要求未联网，也未移植第三方代码。未新增或更新依赖。交付属于离线协议返修，不是独立验收，也不证明项目固定目标已实现。

## 4. 双环境运行记录

工作目录为项目根目录，以下为实际执行的 PowerShell 命令。审计脚本复用前核对 SHA-256，与任务书固定值一致：`B7EDCB946C977894553AFCDF78E9260E02C9FBD32EB68443E0906FA42C9AFD77`。

散列核对命令：

```powershell
Get-FileHash -Algorithm SHA256 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' | Select-Object Algorithm,Hash
```

修订前先用以下审计命令运行新集成测试，14 项中 2 项失败、退出码 1；这是预期的旧实现复现。实现后同一命令的单模块复跑为 14/14、退出码 0；之后加入同句拼接变体，最终五模块回归为 93/93：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_natural_language_protocol
```

Python 3.12.10：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 --version
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_natural_language_protocol test_pre_c_revision test_z02_intent test_stage_c_revision test_deepseek_client
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
```

Python 3.14.7：

```powershell
& 'D:/python/python.exe' -B -X utf8 --version
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_natural_language_protocol test_pre_c_revision test_z02_intent test_stage_c_revision test_deepseek_client
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
```

| 检查 | Python 3.12.10 | Python 3.14.7 |
| --- | --- | --- |
| 完整单测 | 155/155 通过，退出码 0 | 155/155 通过，退出码 0 |
| 指定五个回归模块 | 93/93 通过，退出码 0 | 93/93 通过，退出码 0 |
| 界面冒烟 | 通过，退出码 0；Tk 8.6.15、SQLite 3.49.1；总开关及点 1/4/5 均关闭 | 通过，退出码 0；Tk 9.0.4、SQLite 3.50.4；总开关及点 1/4/5 均关闭 |
| 默认 dry-run | `planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`，退出码 0 | 同左，退出码 0 |
| 依赖变化 | 无新增或更新 | 无新增或更新 |

以上各次经审计执行的计数均为：画像文件打开 `0`、画像 SQLite 连接 `0`、留出路径打开 `0`、评测路径打开 `0`、socket 网络事件 `0`、HTTP/API transport 尝试 `0`。没有失败或跳过项。审计仅覆盖各次受审计的 Python 运行时，不是 Windows 内核级或整机审计。

## 5. 外部调用与许可

本轮真实模型、API、HTTP 和网络调用：无。FakeAdapter 只在内存返回合成候选；没有打开真实调用路径。Python 标准库为唯一新增检查所需机制；没有第三方依赖、代码、模型或数据集变更，也没有新的许可证义务。

## 6. 验收边界

本轮建立并验证的是离线自然语言协议的保守推断相关性筛查、unknown 边界与合成行为回归。结果交由指挥模型独立验收；本说明不替代独立验收。完成后停下等待验收，不运行真实 API、不要求队友作答或评分、不冻结画像、不开始阶段 D。
