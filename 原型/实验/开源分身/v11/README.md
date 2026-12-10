# v11：模型事实抽取接入显式时间窗

## 目的

v10 已经证明预登记结构化事实上的时间窗判定可用，但还没有验证“事实由模型从题面
抽取”时会发生什么。v11 把这两个层次接起来：

1. 画像条件只向模型提供 `kind/subject/predicate/object/unit` 和需要读取的字段。
2. 模型返回场景事实和逐字 `source_span`，不接收期望时间、星期、状态或阈值。
3. 宿主先校验来源，再生成 `condition` / `scope` 角色证据。
4. 跨午夜规则日只根据题面显式星期和时刻推导。
5. v10 的 `TimeWindowSpec` 再做左闭右开区间判定。

模型抽出的对象、状态、时间或来源只要不成立，就安全拒绝或返回未知；不能拿题面或
回答主张反过来证明自己的条件。

## 本轮边界

- 场景仍只限大学宿舍分配。
- 当前开发结果来自离线精确传输，不是 DeepSeek 真实模型准确率。
- 没有读取真实画像、队友答案或评分正文。
- v10 fresh 已退役，没有被复用。
- 没有按题号、固定答句或宿舍关键词表增加分支。

## 开发集

`cases/model_extraction_dev_v11.json` 包含 24 道新宿舍题，覆盖：

- 跨午夜窗口的起点、终点和次日时段；
- 同日窗口边界；
- 星期锚点及跨午夜规则日；
- 进行中、计划中和已完成事件状态；
- 缺失时区、缺失时钟、范围证据不足；
- 条件证据与范围证据来自不同逐字片段。

开发集 SHA-256：
`29F1E3205A615CB1DF8F28A8622C5F9CC6AB8BC5EEC671FB0482852D019EE2D4`

离线精确传输结果：

| 指标 | 结果 |
| --- | --- |
| 金标准事实判定 | `24/24` |
| 模型结构事实完全一致 | `24/24` |
| 抽取事实最终判定 | `24/24` |
| 来源错误 | `0` |
| 误支持 | `0` |
| 缺口漏项 | `0` |

这份结果只证明真实模板抽取客户端、来源校验和 v10 时间窗之间的接线正确。离线传输
直接返回测试夹具中的金标准事实，不能写成中文模型抽取能力或本人相似度。

## 命令

离线复验：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v11/tests -v

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v11/run_mock_dev.py
```

默认 dry-run：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v11/run_extraction.py
```

## 冻结与 fresh 状态

- 代码冻结清单：
  `artifacts/model-extraction-code-v11-freeze.json`
- 代码冻结清单 SHA-256：
  `0E13A4CD6270A87F4307EAA66017196E482CFEB2AA5BE45942B3AEB6435DEF28`
- fresh 数据集：
  `cases/model_extraction_fresh_v11_once.json`
- fresh 数据集 SHA-256：
  `AF653B2C4B9B83E5450CC96EF72A99A9DBEF4870B6184E5E6D6FED3ABEB25386`
- fresh 封存清单：
  `artifacts/model-extraction-fresh-v11-freeze.json`
- fresh 封存清单 SHA-256：
  `EA3C237114E7A55F0EF03D0DA96AB1FFA326B02EA5AA83FE3DC3FEA49FB08300`

fresh 已在负责人本机运行一次并消费一次性 marker：
`artifacts/model-extraction-fresh-v11-freeze.used.json` 已存在。运行在 `V11F-Q08`
返回 `CANDIDATE_STRUCTURE_INVALID`，入口按失败关闭策略停止，前 7 道题已完成；
共 15 次 API 请求，均结算，花费 `¥0.051126`。结果文件为
`artifacts/model-extraction-v11-live-20261209T024302Z.json`，SHA-256 为
`BC5DC52804958B8FF27DA0F950FC659012F3D3FDAA568D1A8A2DC17CB70B6A32`。
该批 fresh 已退役，不能重跑、删除 marker 或据此补题号、关键词、阈值和固定规则。

这次运行没有完整的 fresh 指标：Q08 结构失败前的 7 道题只能作为运行诊断，不能写成
准确率通过或失败。脱敏诊断只能确认候选顶层对象、模板结果行数和字段名形状，尚不能
区分 `observed=true` 空事实、`observed=false` 带事实、索引错误、字段类型错误和
模板 core 不一致；v12 因此改为显式记录这些结构原因，并只允许已结算的结构错误将当前
场景降为 `unknown`，运输、台账、用量或预算不确定仍整体停止。

下面是已经执行过的历史命令，仅用于审计，不得再次运行。fresh marker 已消费，重新执行
会被入口阻断；也不得删除 marker 后绕过一次性约束。

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v11\run_extraction.py `
  --dataset 原型\实验\开源分身\v11\cases\model_extraction_fresh_v11_once.json `
  --freeze 原型\实验\开源分身\v11\artifacts\model-extraction-fresh-v11-freeze.json `
  --live
```

成功、失败或中途停止都会消费一次性 marker。不得删除 marker 后重跑，也不得根据 fresh
结果修改提示词、阈值、来源规则、题号特判或固定答句。

## GitHub 方法映射

- GraphRAG：分离事实主体、对象、状态、时间和来源文本；没有导入仓库。
- LettuceDetect：采用来源 ID、Unicode 字符区间和逐字 quote 的定位契约；中文模型
  仍未安装或运行。
- Instructor：只参考结构验证与失败关闭；没有把结构合法当作事实真实。
- v10 项目内确定性时间窗：实际执行区间和规则日判断。

完整设计、冻结哈希和 fresh 状态见
`交付/阶段C-v11模型事实抽取与时间窗集成-v1.md`。
