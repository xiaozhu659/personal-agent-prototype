# 阶段 C：强模型切换评估与回退 v1

日期：2026-12-08

## 最终结论

默认外部模型仍为 `deepseek-flash`，文档版本
`DeepSeek-V4.1-Flash-1017`。

项目曾临时把默认值切到 `deepseek-v4-pro`，但该改动只替换外部请求模型，
没有实现“完整画像 + 强模型结构化草稿 + 场景事实抽取 + 确定性条件比较 +
独立复核”的架构，因此不能解决当前漏召回、条件状态和过拟合问题。项目负责人
随后要求改回，现已恢复 Flash 为默认。

V4 Pro 的已核对元数据仍保留在 `原型/model_profiles.py`，只可通过进程环境
变量 `DORM_AGENT_MODEL=deepseek-v4-pro` 显式选择；未登记模型名失败关闭。

## 官方核对

核对日期：2026-12-08

- <https://api-docs.deepseek.com/quick_start/pricing>
- <https://api-docs.deepseek.com/zh-cn/quick_start/pricing/>
- <https://api-docs.deepseek.com/guides/json_mode>
- <https://api-docs.deepseek.com/guides/thinking_mode>

| 项目 | `deepseek-flash` | `deepseek-v4-pro` |
| --- | ---: | ---: |
| 文档版本 | DeepSeek-V4.1-Flash-1017 | DeepSeek-V4-Pro-0813 |
| 高峰输入未命中缓存 | $0.30 / 1M tokens | $1.32 / 1M tokens |
| 高峰输出 | $1.20 / 1M tokens | $3.96 / 1M tokens |
| 中文页高峰输入/输出 | ¥2 / ¥8 | ¥9 / ¥27 |
| 并发限制 | 2500 | 500 |
| 图像理解 | 支持 | 不支持 |

## 本次保留的实现

- `原型/model_profiles.py` 集中登记两个模型的别名、版本、价格和能力。
- `原型/deepseek_client.py` 默认解析 Flash；新请求按当前选择模型的费率
  预留和结算。
- 旧 Flash 台账继续有效，历史支出仍计入同一人民币 100 元累计上限。
- 没有修改检索阈值、提示词、条件规则、冻结代码或已退役题集。

## 验证

本轮全部为离线验证，没有网络模型请求：

- 生产原型测试：`335/335`。
- 原有开源分身实验测试：`18/18`。
- v8 隔离测试：`10/10`。
- `py_compile` 通过。
- `pip check`：`No broken requirements found.`
- `git diff --check`：没有空白错误。

## 架构边界

默认模型恢复 Flash 只表示不再把模型升级误当作架构修复。真正的下一步仍是
把 V4 Pro 或其他强模型接入 v8b 的第一模型与独立复核路径，用未参与开发的
新开发题验证，冻结后再用另一批全新题只复验一次。
