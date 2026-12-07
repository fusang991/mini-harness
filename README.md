# mini-harness

mini-harness 是一个用 Python 写的教学项目，展示语言模型如何通过工具读取代码、修改文件和运行命令。

- [main.py](main.py) 是命令行入口。它读取模型配置和工作目录，创建 API 客户端，再把用户输入交给 `ModelLoop`。可以通过 `-p` 执行一次任务，也可以在终端连续对话。
- [src/agentic_loop.py](src/agentic_loop.py) 实现模型调用循环。每轮把对话历史和工具列表发给模型；如果模型请求工具，就执行调用，把结果连同调用 ID 写回对话历史，再发起下一轮请求。模型直接给出文本回答时，循环结束。
- [src/tools.py](src/tools.py) 注册 `read`、`edit`、`bash`、`write` 四个工具。每项包含说明、参数和执行函数。`tool_schemas()` 从注册表生成发给模型的工具列表，`execute_tool()` 校验参数并调用对应函数。读文件、精确替换文本和写文件的实现都在这里。
- [src/bash_tool.py](src/bash_tool.py) 实现 `bash` 工具。它在工作目录启动 Bash，用 Linux Landlock 限制文件访问，收集退出状态和输出，并在命令超时后终止进程。
- [src/prompts.py](src/prompts.py) 定义系统提示词，告诉模型如何处理代码任务：先读相关源码，做最小改动，再检查修改并说明验证结果。

这五个文件演示了一个 coding agent 如何工作：模型决定下一步调用哪个工具，harness 执行它，再把结果交回模型。
