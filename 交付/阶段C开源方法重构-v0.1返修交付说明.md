# 阶段 C 开源方法重构 v0.1 返修交付说明

日期：2026-12-04  
范围：大学宿舍合成生成对照实验路径  
状态：等待指挥模型先核任务一诊断表，再实际复验

## 1. 完成了什么

本轮围绕固定目标——在大学宿舍场景自然交流，依据本人确认的画像对问卷未覆盖情境作有限且可解释的推断，区分确认、推断和未知，并只在补充信息会影响建议时追问——准备生成与自动取证分开验证的实验路径。本交付只证明离线接线和结构行为，不证明真实生成质量或本人相似度。

- **任务一，诊断“证据不足”链路。** 用同批合成输入对照旧路径与新自动取证路径，逐段计数并标出失败原因，见第 2 节。诊断材料来自代码、合成运行和此前获准的聚合统计。
- **任务二，条件适用性。** 在 原型/实验/开源分身/retrieval_v2.py 与 原型/实验/开源分身/pilot_pipeline.py 中，改用明确的结构化条件事实判定适用性。题面自由文本、否定词和字符距离不再决定条件适用性；未知条件保留未知，条件不明的依据不被选中并传给生成提示。场景、有效期、隐私、来源及授权筛选仍保留。字符 n-gram 只用于候选相关性排序。
- **任务三，红线误拦。** 在 原型/实验/开源分身/redlines.py 收窄普通协商建议的承诺判定，并以 原型/实验/开源分身/cases/redline_cases_v2.json 和 test_redlines.py 覆盖不同措辞的协商建议和承诺反例。结构校验仍检查引用编号及确认状态。当前合成红线用例 28/28 通过；依据支持与语义边界仍需人工判断。
- **任务四，生成对照与分流。** 在 原型/实验/开源分身/run_pilot.py、pilot_pipeline.py、prompts.py 和 generate.py 接入 generation-comparison。该模式绕过自动相关性选择与排序，但仍做场景、条件、有效期、隐私、授权和红线检查，使用同一提示及生成入口。automatic 路径保留用于后续同题比较。真实试跑须显式指定新合成题集和 generation-comparison。
- **任务五，离线复现与兼容核对。** 仅使用 原型/.venv/Scripts/python.exe 的 Python 3.12，以 -B -X utf8 运行；每组测试的 LOCALAPPDATA 均指向临时隔离目录。新增题集、红线回归、生成对照测试及复现结果见第 4 节。run_stage_c.py 到 core.py 的 11 项导入兼容核对通过。

### Git 与实验文件清单

开始时 原型/实验/开源分身/ 有 22 个 Git 尚未跟踪文件，没有该目录下的已跟踪文件差异；本轮新增 8 个后，该目录现有 30 个未跟踪文件。由于这些文件均未跟踪，Git diff 不会显示其内容级变更，以下清单说明起始基线与本轮新增，不把工作区外的旧文件算成本轮改动。

本轮新增的 8 个文件：

- 原型/实验/开源分身/cases/pilot_scenarios_v2.json
- 原型/实验/开源分身/cases/pilot_scenarios_v3.json
- 原型/实验/开源分身/cases/pilot_scenarios_v4.json
- 原型/实验/开源分身/cases/redline_cases_v2.json
- 原型/实验/开源分身/cases/test_redlines.py
- 原型/实验/开源分身/cases/test_run_pilot.py
- 原型/实验/开源分身/pilot_pipeline.py
- 原型/实验/开源分身/retrieval_ranking.py

该目录当前全部 30 个未跟踪文件：

- 根目录：README.md、client.py、generate.py、pilot_ledger.py、pilot_pipeline.py、prompts.py、redlines.py、report.py、retrieval_ranking.py、retrieval_v2.py、run_pilot.py、sitecustomize.py、synthetic_transport.py。
- cases：pilot_scenarios_v1.json、pilot_scenarios_v2.json、pilot_scenarios_v3.json、pilot_scenarios_v4.json、redline_cases_v1.json、redline_cases_v2.json、test_redlines.py、test_retrieval_v2.py、test_run_pilot.py。
- third_party/genagents：LICENSE、NOTICE.md、interaction_excerpt.py、memory_retrieval_excerpt.py、utterance_v1_excerpt.txt。
- third_party/inspect_ai：LICENSE、NOTICE.md、grouped_excerpt.txt。

起始 22 个文件是上述 30 个文件去掉本轮新增的 8 个。开始时 Git 还显示 AGENTS.md 与 验收记录.md 有工作区改动，以及交付和归档下的其他未跟踪文件；这些不是本轮改动。本轮没有移动或归档正式入口、旧代码、旧测试、旧台账或旧日志，也没有改写验收记录。

## 2. 没做、没做完、与大纲不一致的地方

- **真实 10 次调用的具体根因尚未验证。** 此前获准的交付聚合统计只显示：10 次真实调用都呈现“证据不足”，其中 2 次候选结构无效。没有追查这些调用的题目归属。本轮合成诊断不能解释那 10 次真实调用。
- **80 条旧日志不能用来解释 10 次真实调用。** 此前交付表列出的 80 条记录均未尝试请求。本轮没有读取日志正文、条件映射或修改日志。
- 没有发起真实模型请求，没有真人评分，没有验证 DeepSeek 的自然度、建议质量、语义依据支持或本人相似度。真人评分状态为“尚未评分”。
- v4 是固定代码和提示词后新准备的两道合成宿舍题：共用冰箱整理、入口鞋物摆放。v4 未运行生成或假传输。若用于调试，须将其改标为开发题，并另准备 v5 两道未调试的新题。
- v1、v2、v3 已用于开发、假传输或回归，只能作为开发题。它们上的假传输通过数是接线验证。
- 红线回归仅覆盖合成用例。28/28 不证明任意自然语言中的语义边界已解决；人工语义复核未完成，不能扩大为通用通过结论。
- 没有把实验路径接回正式入口，也没有移动旧代码或旧测试。须等指挥模型复验后再讨论这些后续动作。

## 3. 需要负责人决定的事项

- **是否在离线验收后操作真实模型小样：**可选择暂不运行，或由负责人在本机亲自运行。建议先等指挥模型核对诊断表并实际复验通过后，再由负责人另行决定；原因是 v4 尚未经模型运行，真实生成质量仍未知。若运行，必须只用 v4 或更新且未调试的新合成题，最多 10 次，generation-comparison 模式，不用真实画像或其他真人材料。
- **累计预算：**仍以人民币 100 元为总上限，按新旧实际支出合计。此前获准的旧支出聚合值为 ¥0.026028；本轮真实支出为 ¥0。当前可用额度据此为 ¥99.973972。离线 dry-run 临时模拟台账显示 ¥0.012480，这不是实际支出或账单。按本轮参数估算，10 次最多预留约 ¥0.332040；真实运行前仍须负责人在本机审阅摘要并自行决定。
- **换题：**若 v4 被用于任何调试，需换为 v5；若 v4 未用于调试且负责人同意小样，才可继续考虑使用 v4。

## 4. 运行与复现

环境为 Windows 项目虚拟环境中的 Python 3.12。所有复验使用项目解释器并加 -B -X utf8；测试 LOCALAPPDATA 单独指向临时目录。以下命令均从项目根目录执行。

实验自动取证 dry-run：

    $isolated = Join-Path $env:TEMP 'softchuang-stagec-final-dryrun'
    New-Item -ItemType Directory -Force -Path $isolated | Out-Null
    $env:LOCALAPPDATA = $isolated
    & '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\run_pilot.py' --dry-run --dataset cases/pilot_scenarios_v1.json --mode automatic

实际输出计数：synthetic_requests=10、fake_transport_posts=10、model_api_requests=0；10 道开发题均进入生成，10/10 候选收到并通过结构校验，失败 0，回退 0，退出码 0。条件筛选检查 10 条依据，8 条适用、2 条因 daypart 不匹配被排除；空依据 4/10，非空依据 6/10。红线回归随运行报告为 28/28。临时模拟台账记 ¥0.012480。全部候选来自假传输，不是模型质量结果。

实验回归：

    $isolated = Join-Path $env:TEMP 'softchuang-stagec-final-regression-check'
    New-Item -ItemType Directory -Force -Path $isolated | Out-Null
    $env:LOCALAPPDATA = $isolated
    & '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\开源分身\cases' -p 'test_*.py' -q

输出为 Ran 12 tests，OK，失败 0，退出码 0。

原型/ tests 保留测试：

    $isolated = Join-Path $env:TEMP 'softchuang-stagec-final-retained'
    New-Item -ItemType Directory -Force -Path $isolated | Out-Null
    $env:LOCALAPPDATA = $isolated
    & '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\tests' -p 'test_*.py' -v

输出为 Ran 194 tests，OK，失败 0，退出码 0。附带的隔离审计计数为受保护资料访问 0、旧日志访问 0、旧台账写入 0、网络尝试 0。受保护目录仅核对路径及文件元数据，未读画像、访谈作答、正式留出题答案或评分材料正文。

run_stage_c.py 到 core.py 的导入兼容检查为 11/11，退出码 0。Git 范围核对命令及结果：

    git status --short --untracked-files=all
    git diff --stat -- 原型/实验/开源分身

第二条对该目录没有显示已跟踪文件差异；第一条列出上文 30 个实验未跟踪文件及工作区原有的其他状态。Python 测试与 dry-run 均未访问网络。

## 5. 外部调用清单

本轮实际外部模型或服务调用：无；API 请求数 0。

代码中存在仅供负责人未来本机运行的 DeepSeek 真实调用路径：

- 原型/实验/开源分身/run_pilot.py:126-129 在 live 分支隐藏读取本机密钥并创建客户端；该分支本轮未运行。
- 原型/实验/开源分身/client.py:56-58 构造并发送客户端请求；dry-run 注入假传输。
- 原型/deepseek_client.py:21、70-74 定义 DeepSeek chat completions 地址及 urllib POST 传输。

未来 generation-comparison 请求的数据类别限于合成宿舍题面、通用提示和通过资格检查的合成依据。当前小样的负责人授权尚待离线验收后另行决定；项目既有决策记录中的模型和预算选择不等同于对本次真实运行的新增决定。

## 6. 第三方依赖与许可证

- StanfordHCI/genagents：固定提交 96854071ef4c2d79c93144c973c7820722d52bab，MIT。来源：https://github.com/StanfordHCI/genagents/tree/96854071ef4c2d79c93144c973c7820722d52bab 。本地 NOTICE 记录了摘录来源、SHA-256 和改写方式；上游代码未执行，摘录不作为运行依赖。
- UKGovernmentBEIS/inspect_ai：固定提交 0a915cb47c4c8bd172225399b8af29888dbd7422，MIT。来源：https://github.com/UKGovernmentBEIS/inspect_ai/tree/0a915cb47c4c8bd172225399b8af29888dbd7422 。本地 NOTICE 记录了摘录来源、SHA-256 和改写方式；上游代码未执行，摘录不作为运行依赖。
- 运行时使用 Python 标准库和项目现有模块。本轮未安装软件或第三方包，没有 NumPy 依赖。
- 本轮没有运行模型，也没有使用第三方数据集；v1 至 v4 题集和依据均为合成材料。未来负责人若决定运行，候选模型仍为 DeepSeek V4.1 Flash，API 名称 deepseek-flash；该模型未在本轮调用。

## 7. 硬规则自查表

《执行大纲》第 5 节称第 3 节有七条硬规则，但当前第 3 节实际编号 1 至 8。为完整覆盖大纲，以下逐条列出八条。

| 编号 | 自查结果 | 证据 |
|---|---|---|
| 1. 未决事项不当定案 | 符合 | 真实模型小样与 v4 使用仍列为负责人待决定；见第 3 节。 |
| 2. 留出测试隔离 | 符合 | 本轮仅用合成题；留出答案正文未读、未复制、未写入实验路径；隔离审计访问计数为 0。 |
| 3. 画像记录带状态及来源等字段 | 不适用 | 本轮未读取或编辑真人画像；直接对照使用合成依据，见 cases/pilot_scenarios_v1.json 至 v4.json。 |
| 4. 不确定时追问，不替本人作承诺，不包装为真人预测 | 不适用 | 没有真实模型生成或真人评分；本轮红线只验证合成结构边界，不能证明自由生成行为符合该规则。 |
| 5. 真实资料与第三方信息的隐私授权 | 符合 | 没有读取受保护资料正文或外发；模型 API 请求数 0；隔离审计网络尝试 0。 |
| 6. 复用前核对许可证 | 符合 | 原型/实验/开源分身/third_party/genagents/NOTICE.md 与 third_party/inspect_ai/NOTICE.md 记录固定提交、MIT、来源和摘录说明。 |
| 7. 结果按场景和维度呈现，不以模型自评代替真人评价 | 符合 | 原型/实验/开源分身/report.py 按组输出；本轮结果为“尚未评分”，不声称模型质量或本人相似度。 |
| 8. 不偏离固定目标 | 符合 | 本交付将生成与取证路径明确标为目标验证前置工作；真实自然度、推断质量与本人相似度均列为尚未验证。 |

## 8. 已知问题与风险

- 对真实 10 次调用只能复述此前获准的聚合结果；题目级归因和具体原因未验证。合成诊断只说明旧路径在同题合成输入上出现检索漏命中，不能把它外推到真实调用。
- dry-run 的 10/10 通过、实验回归 12/12、保留测试 194/194 只证明接线、结构校验及既有回归，不代表真实模型输出质量。
- v4 两道新合成题未运行；如果它们被调试，必须换 v5 后再做真实小样。
- 红线用例的 28/28 通过范围仅限当前合成案例。不得增添句式匹配来覆盖固定例子；若出现新误拦或漏拦，应记录未覆盖范围并由人工评估是否能通用解决。
- 自动取证与直接生成的真实模型同题比较、提示词质量、自然交流、未知时是否恰当追问、建议是否得到依据支持以及本人相似度均尚待验证。
- 本轮没有真人评分，状态为“尚未评分”。没有评分数据，不生成真人评测结论。

本交付完成后停止，等待指挥模型先核对第 2 节诊断表并实际复验。验收结果由指挥模型追加到验收记录.md。
