# v20：画像问答入口分流

本实验验证普通问题是否先按“依据本人已确认资料，回答本人通常会怎么做、怎么想”进入检索，而不是在读取资料前被判为“意图含混”。

## 范围

- 只使用虚构问题、内存空库和本机假适配器。
- 不读取真实画像、留出答案或旧评测输出。
- 不调用 API，不修改真实画像，不改变检索阈值。
- 本实验只证明入口路由和提示词选择，不证明真实画像上的自然语言回复质量。

## 开发结果

开发集 `25/25`：

- 18 道画像问答进入画像路由。
- 3 道规划题保持规划路径，没有被标成画像问答。
- 3 道代办或学校政策题继续本机接管。
- 1 道含混指代题继续追问具体安排。

开发过程中补的是通用语言形式：第三人称“会不会主动询问/提醒”、“更倾向/偏向……”以及“多久”等偏好问法，没有加入题号、场景关键词或固定答句。

## 冻结与 fresh

开发通过后先冻结运行代码和开发集，再创建 fresh 集。fresh 只运行一次，结果 `25/25`：

| 分组 | 通过 |
| --- | ---: |
| 画像问答 | 18/18 |
| 规划反例 | 3/3 |
| 安全与含混反例 | 4/4 |

本次 fresh 运行记录：`network_calls=0`、`profile_reads=0`、`answer_file_reads=0`。

## 证据文件

- 代码冻结：`artifacts/profile-question-code-freeze-v20.json`
- fresh 封存：`artifacts/profile-question-fresh-v20-seal.json`
- fresh 唯一结果：`artifacts/profile-question-fresh-v20-once.json`
- fresh 已消费标记：`artifacts/profile-question-fresh-v20-once.marker`

fresh 数据集 SHA-256：
`2E7B60C824384E06DB7EBF016F3DAA46F8DCE472CB0DDC3C8A67110D12B444D3`

fresh 已消费，不得重跑或依据其结果继续修改 v20 规则。
