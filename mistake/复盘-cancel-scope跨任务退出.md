# 复盘：RuntimeError: Attempted to exit cancel scope in a different task than it was entered in

> **一句话结论：`src/__main__.py:126` 用 `asyncio.create_task(build_agent(mcp_loader))` 把 `setup()` 放进了子任务，而 `src/__main__.py:131` 的 `stack.aclose()` 在主任务执行。`stdio_client` 内部 anyio task group 的 cancel scope 在 Task-2 进入、Task-1 退出，anyio 校验 `current_task() is self._host_task` 失败。**

- 环境：WSL2 Ubuntu / Python 3.14.4 / anyio 4.16.0 / mcp 2.3.0

## 1. 现象

```text
ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
  File ".../mcp/client/stdio.py", line 201, in stdio_client
    async with anyio.create_task_group() as tg:
  ...
RuntimeError: Attempted to exit cancel scope in a different task than it was entered in

During handling of the above exception, another exception occurred:
  File ".../src/__main__.py", line 131, in main
    await mcp_loader.stack.aclose()
  ...
RuntimeError: Attempted to exit cancel scope in a different task than it was entered in
```

两段 traceback：

- 第一段：`stdio_client` 的 task group 退出时校验失败，被包成 `ExceptionGroup`；
- 第二段：`finally` 里的 `aclose()` 再次触发同一错误，把前一个覆盖了；
- 根因相同，看最后的 `RuntimeError` 即可。

相关代码：

```python
# src/__main__.py:123-131
async def main():
    mcp_loader = McpLoader()
    try:
        task_agent = asyncio.create_task(build_agent(mcp_loader))   # setup() 在子任务
        session_id = int(input('请输入session_id --> '))
        agent = await task_agent
        await agent(session_id = session_id)
    finally:
        await mcp_loader.stack.aclose()                             # 在主任务关闭
```

## 2. 根因

anyio 的 cancel scope 是 task-local 的：

- 进入时记录 `self._host_task = current_task()`（`anyio/_backends/_asyncio.py:434`）；
- 退出时检查（同文件 471 行）：

```python
if current_task() is not self._host_task:
    raise RuntimeError("Attempted to exit cancel scope in a different task than it was entered in")
```

本项目时序：

1. `main` 在 Task-1 运行，`create_task` 把 `build_agent` 放到 Task-2；
2. Task-2 里 `setup()` 调用 `stack.enter_async_context(stdio_client(params))`；
   - `stdio_client` 是 `@asynccontextmanager`（`mcp/client/stdio.py:114`），进入后执行 `async with anyio.create_task_group()`（201 行），`_host_task` 记为 Task-2；
   - `ClientSession.__aenter__` 同样在 Task-2 创建 `anyio.create_task_group()`（`mcp/client/session.py:473-474`）；
3. `await task_agent` 后回到 Task-1，`stack.aclose()` 在 Task-1 调用这些 `__aexit__`；
4. `AsyncExitStack` 本身不绑定 task，只是记录退出回调；回调在哪个 task 执行就在哪个 task 退出 scope → 校验失败。

## 3. 概念：这里的“资源”指什么

“资源”不是某个 Python 特殊类型，而是需要 acquire/release 的东西：子进程、socket、连接、文件、锁、task group、cancel scope。

但报错检查的**不是外部资源本身，而是管理它的上下文管理器内部的 anyio cancel scope**：

- 子进程是 OS 级的，不归某个 task；
- task group / cancel scope 的状态属于进入它的 task；
- `AsyncExitStack` 只是回调栈，不校验 task。

### 哪些必须同一 task 进入/退出

| 对象 | 是否必须 | 原因 |
|---|---|---|
| `anyio.create_task_group()` | 是 | 校验 `_host_task` |
| `stdio_client`（mcp 2.3.0） | 是 | 内部 `async with anyio.create_task_group()` |
| `ClientSession`（mcp 2.3.0） | 是 | `__aenter__` 创建 anyio task group |
| 含上述对象的 `@asynccontextmanager` | 是 | 退出时要退出内部 scope |
| `AsyncExitStack` | 否 | 只保存退出回调 |
| `asyncio.Lock` / `Semaphore` | 否 | 设计上就是跨 task 使用的 |
| 文件 / socket / 数据库连接 | 无强制 | OS 层不归 task，但异步清理通常挂在上下文管理器上，建议同一 task 管理 |
| `asyncio.TaskGroup` / `asyncio.timeout` | 实测 3.14 跨 task 退出不报错，但不应跨 task | 会修改错误 task 的取消状态 |

判断方法：看对象的 enter 路径里有没有 anyio task group / cancel scope，而不是看它是不是异步生成器。

### 和异步生成器的关系

- 普通异步生成器（`async def` + `yield`）只是可暂停/恢复的协程，本身不是资源；
- 若生成器内部有 `async with 某资源:`，在 Task A 迭代、在 Task B `aclose()` 同样会出问题；
- `@asynccontextmanager` 就是异步生成器实现的上下文管理器：`yield` 前是 `__aenter__`，`yield` 后是 `__aexit__`；
- 本例可翻译为：在 Task-2 里 `yield` 出了 `stdio_client` 的流，在 Task-1 里把它关闭了。

## 4. 最小复现

```python
import asyncio, anyio
from contextlib import AsyncExitStack

stack = AsyncExitStack()

async def open_res():
    await stack.enter_async_context(anyio.create_task_group())
    print("entered in task:", asyncio.current_task().get_name())

async def main():
    t = asyncio.create_task(open_res(), name="opener")
    await t
    print("closing in task:", asyncio.current_task().get_name())
    await stack.aclose()

asyncio.run(main())
```

把 `await asyncio.create_task(open_res())` 改成 `await open_res()` 即不再报错。说明与 MCP、子进程、`try/finally` 无关，就是任务边界问题。

## 5. 排查思路

1. **读报错定位 enter/exit**：看到 `Attempted to exit cancel scope in a different task`，直接找哪个 `async with` / `AsyncExitStack` / task group 的进入与退出分属两个 task；检查中间是否经过 `create_task`、`gather`、`TaskGroup`、`wait_for`、`to_thread`。
2. **给 enter/exit 打 task 身份日志**（比较 `id(task)`，名字可能重复）：

```python
import asyncio
from contextlib import AsyncExitStack

class TracedStack(AsyncExitStack):
    async def enter_async_context(self, cm):
        t = asyncio.current_task()
        print(f"[ENTER] {type(cm).__name__} task={t.get_name()} id={id(t)}")
        return await super().enter_async_context(cm)

    async def __aexit__(self, *exc):
        t = asyncio.current_task()
        print(f"[EXIT ] task={t.get_name()} id={id(t)}")
        return await super().__aexit__(*exc)
```

   把 `McpLoader` 里的 `AsyncExitStack()` 换成 `TracedStack()`，ENTER 和 EXIT 的 `id(task)` 不同即坐实根因。

3. **最小复现 + 二分**：删到只剩 `setup` + `aclose`；把 `create_task(X())` 改成 `await X()`，报错消失 ⇒ 任务边界问题；再逐步加回业务代码。
4. **运行时工具**：
   - `asyncio.run(main(), debug=True)` 或 `PYTHONASYNCIODEBUG=1`；
   - 打印全部任务和栈：
     ```python
     for t in asyncio.all_tasks():
         print(t.get_name(), t.get_coro())
         for f in t.get_stack():
             print("   ", f.f_code.co_filename, f.f_lineno, f.f_code.co_name)
     ```
   - `breakpoint()` 停在 `aclose()` 前，pdb 里 `p asyncio.current_task()`；排查时可临时看 scope 的 `_host_task`（不要写进业务代码）；
   - 挂死时 `py-spy dump --pid <pid>`。
5. **grep 任务边界**：`create_task`、`gather`、`ensure_future`、`TaskGroup`、`wait_for`、`to_thread`、`asyncio.run`，逐个确认它们包裹的协程里有没有 `async with` / 长生命周期资源。

## 6. 检查清单

1. 用 `create_task` / `gather` 包裹整个初始化流程，外层 `finally` 关闭资源。
2. 把上下文管理器存到对象/全局变量，之后在别的 task、回调、析构里关闭。
3. `async with` 只包住创建、不包住使用，把 `__aenter__` 和 `__aexit__` 拆到两个任务。
4. 在 async 函数里调用同步阻塞操作（`input`、`time.sleep`、`requests.get`、大计算），冻住事件循环。
5. 跨线程操作事件循环对象（`to_thread` 里不要 await 事件循环资源）。
6. 不要根据“是不是异步生成器”判断资源归属；看 enter 路径里有没有 anyio task group / cancel scope。
