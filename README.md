# SSE End Check · 检查流式回答有没有完整结束

能读出一段回答，并不能证明所有数据都已收到。这个 Python 工具只读检查本地 Chat Completions 原始 SSE 字节流，用空行判断帧是否提交，再检查结束标记是否唯一且位于末尾。无需代理、模型或第三方库。

## 快速运行

在仓库根目录使用 Python 3.10+。

```sh
python -B sse_end.py complete.sse
python -B sse_end.py complete.sse --chunk-size 1
python -B -m unittest -v
```

[样例](complete.sse) 中包含中文、多行数据、用量帧及注释。前两条命令分别按默认 64 KiB 和单字节读取，结果相同。

```json
{"frames": 2, "done_markers": 1, "complete": true, "issues": {}}
```

## ✨ 改进点 (My Contributions)

- 在字节层处理 LF、CRLF 和 CR，跨块保留行内容。遇到空行才合并同一帧的多条 `data:`，避免将拆开的中文或 JSON 分片误判为错误。
- 区分缺少结束标记、结束帧缺空行、重复结束、结束后仍有数据。正文中的 `[DONE]` 字符串和注释都不会被当作结束标记。
- 只输出计数和每类问题首次出现的物理行号，不打印正文。无需把完整响应保存在内存中。

## 输入与诊断

输入应是保留行分隔符和空行的原始 SSE 文件。重建后的回答、JSON 事件数组和 SQLite 记录可能已经省略了结束标记，无法直接用于该检查。一次只检查一条流。

非结束数据帧应是 UTF-8 JSON 对象，且 `choices` 为数组，允许用量帧的空数组。结束帧须有独立的 `data: [DONE]` 和终止空行，且无显式 `event:` 字段。允许心跳注释。`frames` 统计所有已提交的非结束数据帧，包含格式异常的帧。

| 诊断 | 含义 |
| --- | --- |
| `missing_done` | 没有已提交的结束帧 |
| `truncated_frame` | 文件在一行中途或等待帧分隔空行时结束 |
| `duplicate_done` / `data_after_done` | 标记重复或标记后仍有数据 |
| `invalid_payload` | 无法解码为带 choices 数组的对象 |
| `no_data` | 没有已提交的数据帧 |

`issues` 中行号从 1 开始，没有具体位置的全流问题使用 null。状态可以并存。例如最后只有 `data: [DONE]` 加一个换行，会同时提示截断和缺少已完成的结束帧。检查通过返回 0，发现问题返回 1，命令参数或文件错误返回 2。

## 验证与边界

[8 项测试](test_sse_end.py) 包含所有双块切分点、逐字节读取、跨行 JSON、半帧截断与错误内容不回显。[检查器](sse_end.py) 只验证上述帧结构，不判断回答是否正确、是否达到长度限制，也不适用其他协议的结束事件。内存用量受最大未完成帧和读取块大小影响。

设计参考 [claude-tap 的 SSE 重组逻辑](https://github.com/liaohch3/claude-tap/blob/9c62dc0f25cf8cdcf46eb858e9310cd57414ddd3/claude_tap/sse.py#L23)。本仓库独立实现结束检查，代码采用 [MIT 许可](LICENSE)。
