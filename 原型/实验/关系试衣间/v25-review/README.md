# 关系试衣间 v25：本机离线明文复核页导出

更新日期：2026-12-19

本目录是 v25 真实措辞证据的独立只读复核工具。它消费 v25 冻结题集与仓库外既有 DPAPI 证据库，在负责人明确接受本机明文风险后生成仓库外离线 HTML；不调用模型、不读取 API Key、不创建费用、不修改 v24/v25 冻结，也不回写真实报告或证据库。

## 文件

| 文件 | 职责 |
| --- | --- |
| `export_review.py` | 校验 v25 冻结与证据库、渲染离线人工复核页、独占写入仓库外 HTML |
| `tests/test_export_review_v25.py` | 确认门、仓库外约束、转义、防覆盖、冻结错配、八题绑定与只读测试 |

## 已导出页面

负责人回复“许导出 v25 本机明文复核页”后，以精确确认标记 `V25_EXPLICIT_PLAINTEXT_REVIEW_EXPORT` 从真实证据库导出：

- 路径：`%LOCALAPPDATA%\DormAgent\development\v25-revision-development\run-1-manual-review.html`
- 大小：`51,328` 字节
- SHA-256：`F3969509AD8E566A4AD9F3D04835FCA824D52DCFE68A215F57722004FA66D8A2`
- 运行：`0fef20dfc96dfa518a5bb774bd8b0dac`
- 冻结题数 `8`、已捕获证据 `8`、自动接纳 `8`、自动拒绝 `0`
- 证据库导出前后 SHA-256 均为 `DD46562BCFF6817025FC46D598892CE6F86DF1932633CA0EDD8FACE11E5915DF`
- 脱敏报告 SHA-256 保持 `B86EEB39601279A30F6F4BBF63FECBFC86F7D1381E2155DED6E49F9EC21FD2F4`
- 真实模型调用 `0`、费用增量 `¥0`、`vault_unchanged=true`、`plaintext_exported=true`

该 HTML 含完整模型候选、最终渲染、原始生成响应和原始复核响应，仅供当前 Windows 用户在本机人工判断。不得复制进仓库、上传、转发或公开；DPAPI 证据库本身仍保留，报告不改写成已导出。

页面包含封存含义、模型措辞、最终渲染、摘要、原始响应折叠区、含义/自然度/模拟边界人工判断、备注及本地评分 JSON 下载。CSP 使用 `connect-src 'none'`、`img-src 'none'`、`object-src 'none'`、`base-uri 'none'`、`form-action 'none'`；无外部资源、无表单、无 `fetch`、无 HTTP 地址。页面特别提示人工重点核对：模型正文是否自行添加封存含义帧之外的前提、时长、频率、程度等限定；主机固定尾句不属于模型正文。

本 README 与仓库测试只含合成占位文本，不含真实模型正文。导出完成不等于人工审阅完成，也不构成自然度、忠实度或本人相似度结论。

## 命令

```powershell
.\原型\.venv\Scripts\python.exe -B -X utf8 .\原型\实验\关系试衣间\v25-review\export_review.py `
  --vault "$env:LOCALAPPDATA\DormAgent\development\v25-revision-development\run-1\wording-evidence-v1.dpapi" `
  --output "$env:LOCALAPPDATA\DormAgent\development\v25-revision-development\run-1-manual-review.html" `
  --confirmation V25_EXPLICIT_PLAINTEXT_REVIEW_EXPORT
```

输出必须是不存在的新 `.html`/`.htm` 文件；写入使用 `O_EXCL`，已存在即拒绝。输出路径若落在项目仓库内会在写入前拒绝。证据库只读，导出前后校验文件哈希；证据序号、题号与含义帧摘要必须与 v25 冻结一致。该命令不会自动重跑，目标页面已存在时不覆盖。

## 验证

- 导出器与测试文件通过 `py_compile`。
- v25 复核导出专项 `5/5`，并在禁止创建套接字的测试中仍为 `5/5`。
- 合成恶意文本在候选、最终渲染或原始响应中出现时只以转义文本显示，不形成可执行标签。
- 真实页面结构核对：`8` 个 `V25W01` 至 `V25W08` 卡片、v25 标题与评分 schema、CSP 存在，未检出 HTTP 地址、表单或 `fetch`。
