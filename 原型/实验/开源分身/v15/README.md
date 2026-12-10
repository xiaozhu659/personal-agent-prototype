# v15 完整合成画像归因实验

本目录只用于回答一个问题：

> 当画像资料完整、来源明确，而且所需证据已经成功召回时，当前链路还会不会在
> 模型事实抽取或支持性判断上失败？

本实验不读取真实画像、队友答案、聊天记录或第三方资料，也没有根据开发结果修改
模型和规则。

## 文件

- `persona/synthetic_persona_v15.json`：32 条完整合成画像；
- `cases/persona_attribution_dev_v15.json`：36 道开发题和 4 个条件探针；
- `persona.py`：画像和题集审计；
- `analysis.py`：召回、Qwen 支持性和条件支持的分层归因；
- `run_dev.py`：开发运行入口；
- `launch_dev.py`：在导入模型客户端前选择 V4 Pro 或 Flash；
- `artifacts/`：真实开发结果和审计日志。

## 当前结果

完整实验说明见
[阶段C-v15合成画像归因-v1.md](../../../../交付/阶段C-v15合成画像归因-v1.md)。

核心结果：

- 画像缺口：`0`
- 候选召回：`36/36`
- 完整画像 + 金标准事实：`36/36`
- 完整画像 + 模型事实：`22/36`
- 严格事实签名：`14/36`
- 总归因：`model_or_support_semantics`

## 运行

零网络 dry-run：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v15\launch_dev.py `
  --model-profile deepseek-v4-pro
```

离线测试：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  -m unittest discover `
  -s 原型\实验\开源分身\v15\tests `
  -p test_v15.py -v
```

live 入口仍需要项目负责人完成各自的数据处理审查和凭据授权。不得在聊天、命令参数、
环境文件、项目文件或日志中传递明文 Key。
