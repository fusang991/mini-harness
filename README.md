# mini-harness

mini-harness 是一个用来学习 **LLM 如何使用工具** 的 Python 项目。给模型一个代码仓库和一句任务描述，观察它怎样查文件、改代码、运行命令，再根据结果决定下一步。设计参考了 pi 的四种常用工具：`read`、`edit`、`bash` 和 `write`。

## 结构：loop + tools

从 [madsLoop.py](madsLoop.py) 进入程序。核心逻辑在两个文件里：

- **Loop** 在 [src/agentic_loop.py](src/agentic_loop.py) 的 `ModelLoop.run()`。它维护消息历史，把工具列表连同消息发给模型。模型返回工具调用时，loop 逐个执行，将结果和对应的 `tool_call_id` 加入历史，继续请求模型。模型直接返回最终文本时，这一轮任务结束。
- **Tools** 在 [src/tools.py](src/tools.py)。这里既有工具的注册信息，也有本地执行入口。模型能看到每个工具的名称、说明和参数；具体的 Python 函数由 harness 在本地调用。

### 工具列表怎么注册

每个工具只在 `TOOLS` 注册表里登记一次，包含参数定义和一个 `handler`。同一份注册信息有两个用途：

1. **给模型看**。`tool_schemas()` 遍历注册表，生成 Chat Completions API 接收的 `tools` 列表。loop 用 `tool_choice="auto"` 发起请求，模型可以选择工具，也可以直接回答。
2. **在本地执行**。`execute_tool()` 根据返回的工具名找到同一条记录，校验参数，调用对应的 `handler`，把执行结果交还给 loop。

| 工具 | 参数 | 执行内容 |
|---|---|---|
| `read` | `path`，可选 `offset` | 读取 UTF-8 文本，长文件可从返回的位置继续读。 |
| `edit` | `path`、`old_text`、`new_text` | 精确替换一段只出现一次的文本。匹配不到或匹配多处都会返回错误。 |
| `bash` | `command` | 在工作目录运行 Bash 命令，返回退出状态和合并输出，例如用 `ls` 找文件、运行项目测试。 |
| `write` | `path`、`content` | 新建或覆盖整个 UTF-8 文件，按需创建父目录。 |

`read`、`edit`、`write` 的函数就在 `tools.py` 中。`bash` 也在这里注册，进程启动、60 秒超时和 Linux Landlock 文件访问限制由 [src/bash_tool.py](src/bash_tool.py) 实现。

### 一次调用长什么样

比如用户问“这个项目怎么启动？”，模型可以请求 `read`，参数为 `{"path":"README.md"}`。harness 读取工作目录里的文件，把内容作为一条 `role="tool"` 消息发回去。下一步由模型决定：已经找到启动命令就回答，缺少信息就继续查文件。

## 运行

使用 Python 3.10+ 和支持工具调用的 OpenAI 兼容 Chat Completions API。要使用全部四个工具，需要 Linux、Bash 及支持 Landlock ABI 3 或更高版本的内核。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# 以下以 OpenRouter 为例，在终端输入 API key
read -rs -p 'OpenRouter API key: ' OPENAI_API_KEY && echo
export OPENAI_API_KEY
export OPENAI_BASE_URL=https://openrouter.ai/api/v1
export MADSLOOP_MODEL=qwen/qwen3.6-35b-a3b

python madsLoop.py -p '读取 README.md，解释这个项目有哪四个工具。' .
```

最后一个参数是工具的工作目录，可以换成目标项目路径。省略 `-p` 可进入交互模式；加上 `--log` 可在 `madsLoop_logs/` 查看模型请求了什么工具、用了哪些参数，以及工具返回了什么。
