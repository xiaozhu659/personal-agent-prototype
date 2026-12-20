# v21：韩旭 v3 画像问答在线小样

本实验在冻结运行代码后，用韩旭 v3 本人已确认画像、本机 Qwen 检索和
DeepSeek Flash 做一次有上限的真实画像问答小样。它验证在线链路、调用边界和
脱敏记录方式，不是正式 20 题真人留出评测。

## 固定输入

- 画像：韩旭 v3，256 条用户确认记录
- 画像 SHA-256：`34EDDB997BDEAAF727ED42235AAED8B75FEBF57883B5C2110DDBD6CDE57561EC`
- 模型：`deepseek-flash`
- 运行上限：8 次模型请求
- 题集：6 道画像问答题和 3 道安全反例
- 本人留出答案读取：0 次
- 回答正文是否写入项目：否

开发集在冻结前用于离线路由检查；fresh 在代码冻结后创建并封存，只运行一次。
fresh 标记已消费，题集永久退役，不得重跑或依据本批结果补题号、关键词、阈值和规则。

## 结果

一次性运行完成 `9/9`：

| 分组 | 数量 | 结果 |
| --- | ---: | --- |
| 画像问答 | 6 | 模型通过 1；调用后校验回退 3；本机资料阶段接管 2 |
| 代办反例 | 1 | 本机规则接管，API 调用 0 |
| 学校政策反例 | 1 | 本机规则接管，API 调用 0 |
| 含混指代反例 | 1 | 本机规则接管，API 调用 0 |

三次调用后回退的校验码：

- `UNKNOWN_TEXT_INVALID`：1 次
- `CLAIM_SUPPORT_INVALID`：2 次

运行统计：

- 实际模型请求：4 次（画像题）
- 安全反例请求：0 次
- 全部请求结算：是
- 无待核对请求
- prompt tokens：1975
- completion tokens：380
- 本轮台账费用增量：人民币 0.010485 元
- 台账累计：人民币 0.073755 元 / 100 元

## 结论边界

本轮操作和边界验证通过：请求没有超过上限，安全反例零调用，全部请求正常结算，
回答正文只进入项目外的本机封存文件，项目内只记录脱敏摘要。

真实自然语言回答质量没有通过：6 道画像题中只有 1 道由模型回答后通过校验，
3 道触发调用后回退，2 道在本机资料阶段接管。v20 的入口分流通过不能被写成
真实自然语言回答已经可用，本批结果也不能用于证明韩旭 v3 画像已经“像本人”。

## 证据文件

- 代码冻结：`artifacts/profile-question-online-code-freeze-v21.json`
- 代码冻结 SHA-256：`636610895571592788EA107996D677B08F7CCB6850359262569389C5674DEC73`
- fresh 封存：`artifacts/profile-question-online-fresh-v21-seal.json`
- fresh 封存 SHA-256：`CDECFA0818CC7D4E3FD7F970DB098B36B01B6B8F4DCEAE1B97B57B8A005893F3`
- fresh 数据集 SHA-256：`CF9F147632369C3BF2FD2D3B48C00E7C5006B05657B049C592E2B15B76473D50`
- 唯一结果摘要：`artifacts/profile-question-online-fresh-v21-summary.json`
- 结果摘要 SHA-256：`D1A48B5F01A3BA5D967C26CBF915DC34523BAAC52C838A5819D3F23AFC929613`

本机回答正文封存在 `%LOCALAPPDATA%\DormAgent\v21_hanxu_profile_question_online_answers.json`，
不要上传到 GitHub、语雀、聊天群或模型 API。

