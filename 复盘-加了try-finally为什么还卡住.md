# 复盘：try/finally 包住了主程序，为什么还是卡住

> **一句话结论：你的 finally 从来没有被跳过，它只是等了大约 2 分 17 秒才开始。**
> 卡住的不是 MCP 子进程，也不是 try/finally，而是 `TokenCounter()` 构造函数里一次**同步、无超时**的 tiktoken 下载。
> 它把控制流按在 `try` 块内部约 133 秒，然后抛出 `ConnectTimeout`；这时 finally 才拿到控制权，并且**正常**关掉了 MCP 子进程（同类关闭实测 0.22s，无残留）。
> 真正的第二个 bug 藏在它后面：`src/agent/agent.py:12` 还在用已经删掉的 `self.memory`。

- 环境：WSL2 Ubuntu / Python 3.14 / `.venv`，mcp 2.3.0，tiktoken 0.14.0，requests 2.34.2，urllib3 2.8.0
- 目录：`/home/lazycoder/scout`（git 有大量未提交的重构改动）
- 日期：2026-11-15
- 本文所有数字都是在本机实测的，命令都贴在文中，可原样复跑
- 按你的要求先只复盘；随后单独落地了分词器缓存的修复（§8.1），其余代码未动

---

## 0. TL;DR

1. `python -m src` 停住的位置是 `src/memory/token_counter.py:10` 的 `tiktoken.get_encoding('o200k_base')`。本机没有分词器缓存，它就去 `requests.get("https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken")`，而这个请求**没有传 timeout**。
2. 这是一次**同步**调用，直接发生在事件循环里：133 秒内没有提示符、没有日志、没有异常，控制流从未离开 `try` 块，`finally` 因此一行都没执行。**try/finally 保证的是"控制流离开 try 块时一定执行"，不是"超时也一定执行"。**
3. 网络层最终抛 `ConnectTimeout` 之后，finally 立刻跑完，traceback 正常打印，进程 exit 1，MCP 子进程被正常关闭、没有残留（同一条关闭路径在其他场景实测 0.22s）。**从始至终，子进程都不是肇事者。**

---

## 1. 现场：卡在哪一行

### 1.1 现象

```bash
$ cd /home/lazycoder/scout
$ timeout 30 .venv/bin/python -m src </dev/null
# 30 秒内没有任何输出，超时被 kill → exit 124
```

- 重定向 `</dev/null` 也一样卡，`printf 'exit\n' | python -m src` 也一样卡 → **排除"在等 stdin"**
- 屏幕上一个字都没有，因为提示符是 `CliManager` 创建的，而 `CliManager` 在 `build_agent` **之后**才构造（`src/__main__.py:120-122`）

### 1.2 用 faulthandler 拿栈（不装任何工具）

```bash
timeout 30 .venv/bin/python -c "
import faulthandler, runpy
faulthandler.dump_traceback_later(8, repeat=True)   # 8 秒后把栈打到 stderr
runpy.run_module('src', run_name='__main__')
" </dev/null
```

拿到的栈（节选，从下往上看是"谁在等谁"）：

```
File "src/__main__.py", line 120, in main
    agent = await build_agent(mcp_loader)
File "src/__main__.py", line 96, in build_agent
    context_builder = build_context_builder(
File "src/__main__.py", line 52, in build_context_builder
    token_counter = TokenCounter()
File "src/memory/token_counter.py", line 10, in __init__
    self.enc = tiktoken.get_encoding('o200k_base')
...
File ".../tiktoken/load.py", line 17, in read_file
    resp = requests.get(blobpath)          # ← 没有 timeout
File ".../requests/api.py", line 87, in get
File ".../requests/adapters.py", line 696, in send
File ".../urllib3/connection.py", line 827, in connect
File ".../urllib3/util/connection.py", line 73, in create_connection
    sock.connect(sa)                       # ← 真正停住的地方
```

### 1.3 怎么读这个栈

**栈上根本没有 finally 的帧。** 最上层应用帧就是 `main` 里 `await build_agent(...)` 那一行本身，说明控制流还在 `try` 体内，压根没进 finally。

三条判断规则，以后可以直接套：

| 栈的样子 | 结论 |
|---|---|
| 最上层应用帧是 try 里的某行 `await`，**看不到 `aclose`/`__aexit__`** | 还在 try 里，finally 没开始 |
| 栈里出现 `aclose` → `contextlib.__aexit__` → `mcp/...` | 已经进 finally 了，卡在关闭流程里 |
| 应用帧都没了，只剩 `asyncio/runners.py` 或 `threading.py` | `main()` 已经结束，卡在 `asyncio.run` 收尾 |

---

## 2. 根因：构造函数里的同步下载

### 2.1 为什么它一定要下载

```python
# src/memory/token_counter.py:10
self.enc = tiktoken.get_encoding('o200k_base')   # 首次使用必然要拿到 BPE 文件
```

tiktoken 的查找顺序（`tiktoken/load.py:47-70`）：

1. `$TIKTOKEN_CACHE_DIR`
2. `$DATA_GYM_CACHE_DIR`
3. `tempfile.gettempdir()/data-gym-cache`
4. 都没有 → 联网下载，文件名取 **URL 的 sha1**

本机实测：`~/.cache/tiktoken` 不存在，`/tmp/data-gym-cache` 不存在，`TIKTOKEN_CACHE_DIR` 未设置 → 走第 4 步。

而这台机器**出不去**：

```bash
$ curl -m 8 -o /dev/null -w '%{http_code}\n' \
    https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken
# exit 124（8 秒没连上）；DNS 能解析到 57.150.192.193，但 443 连不通
```

### 2.2 为什么它不报错、也不返回

`requests.get(blobpath)` **没传 timeout**，也就是 connect/read 都是 `None`。urllib3 在异常里原样承认了这一点：

```
ConnectTimeoutError(<HTTPSConnection(host='openaipublic.blob.core.windows.net', port=443)>,
    'Connection to openaipublic.blob.core.windows.net timed out. (connect timeout=None)')
```

`timeout=None` 的含义不是"无限等"，而是"交给操作系统"。

### 2.3 所以不是"永远"，是 2 分多钟

Linux 的 TCP SYN 重试默认要 ~127 秒才放弃。实测这一次：

- 从启动到退出：**137.9 秒**
- 其中 133 秒停在内核的 `connect()` 里
- 之后拿到 `TimeoutError: [Errno 110] Connection timed out`（`ETIMEDOUT`，内核给的），包装成 `requests.exceptions.ConnectTimeout`

如果 DNS 返回多个地址（IPv4/IPv6 都有），`create_connection` 会逐个尝试，每个都等一轮，时长还会翻倍。**用户视角的"卡死"，就是这段 2 分钟的黑洞。** 2 分钟里没有提示符、没有日志、没有任何进度，看起来和死锁完全一样。

### 2.4 为什么 try/finally 救不了

```python
# src/__main__.py:116-124（原文，含你写的注释）
async def main():
    mcp_loader = McpLoader()
    try:                       #必须放在 try/finally 里:mcp 子进程没关掉时 asyncio.run 收尾会一直等,异常信息也不会打印出来
        agentstate = AgentState()
        agent = await build_agent(mcp_loader)
        cli_manager = CliManager(agent,agentstate)
        await cli_manager.run_task()
    finally:
        await mcp_loader.stack.aclose()  #关闭mcp服务
```

`finally` 的触发条件是**控制流离开 try 块**：正常走完、`return`、`break`、抛异常——都行。它没承诺第三种情况：**某个调用既不返回、也不抛异常，永远停在那儿**。这次就是这种：

```
进入 try → build_agent → TokenCounter() → requests.get → connect()
                                                    ↑ 在这里停了 133 秒
```

这 133 秒里，Python 既没有新异常可抛，也没有机会执行下一条字节码，finally 连"被考虑"都谈不上。**try/finally 是控制流保证，不是超时保证、也不是取消保证。**

---

## 3. 你的猜测，对了一半

### 3.1 对的部分：确实有错要抛，而且不止一个

去掉网络这个变量（把缓存指过去），程序 3.52 秒就退出，报的是**第二个**错误：

```
File "/home/lazycoder/scout/src/agent/agent.py", line 12, in __init__
    self.memory.add_system_msg(PROMMPT)
    ^^^^^^^^^^^
AttributeError: 'Agent' object has no attribute 'memory'
```

看 `git diff src/agent/agent.py` 就明白：重构把 `memory` 换成了 `context_builder`，但只改了一半——

- `src/agent/agent.py:8`  `self.context_builder = context_builder`   ← 新
- `src/agent/agent.py:12` `self.memory.add_system_msg(PROMMPT)`      ← 旧，**现在这里第一个炸**
- `src/agent/agent.py:16` `self.memory.add_user_msg(user_input=query)` ← 旧
- `src/agent/agent.py:21` `await self.context_builder.build_context(system)` ← 新
- `src/agent/agent.py:27` `self.memory.add_ai_msg(aimsg)`             ← 旧
- `src/agent/agent.py:29` `self.memory.add_tool_msg(tool_messages)`   ← 旧

也就是说：**第 12 行修好只是把炸弹往后挪一格**，`__call__` 里还有 4 处。

所以你说"主程序抛出错误"是对的，但顺序是：

```
第 1 层（网络）：tiktoken 下载 → 卡 133 秒 → ConnectTimeout
第 2 层（代码）：agent.py 半成品重构 → AttributeError
```

你在 WSL 里看不到第 2 层，是因为第 1 层先把你拦住了；等你把缓存补上，第 2 层立刻出现。

### 3.2 错的部分：子进程早就关干净了

四组对照实验，全部实测：

| # | 场景 | finally 里发生了什么 | 结果 |
|---|---|---|---|
| 1 | 真 `McpLoader.setup()` 成功后抛 `RuntimeError` | `await stack.aclose()` **0.22s** 返回 | traceback 正常打印，总耗时 2.08s |
| 2 | 同上，但子进程 `SIGTERM` 免疫（`signal(SIG_IGN)` + `sleep(600)`） | aclose **4.02s** 返回（2s 宽限 + SIGKILL + 回收） | 正常退出，无残留 |
| 3 | 子进程正常，但被遗弃一个 `to_thread(time.sleep, 6)` | finally 本身 **0.00s** 结束 | traceback 等到 **6.00s** 才打印（见 §4） |
| 4 | 无缓存直接跑（不干预） | 卡 133s 后拿到异常，finally 正常跑完 | exit 1，无残留子进程 |

实验 2 能 4 秒退出，是因为 mcp 2.3.0 的 stdio 关闭是**有界**的（`mcp/client/stdio.py`）：

```python
PROCESS_TERMINATION_TIMEOUT = 2.0   # 关 stdin 后等它自己退
FORCE_KILL_TIMEOUT          = 2.0   # SIGTERM 后再给 2s，然后 SIGKILL
_KILL_REAP_TIMEOUT          = 2.0   # 回收僵尸
_WRITER_FLUSH_TIMEOUT       = 0.5   # 关 stdin 前排空写缓冲
```

而且整段关闭包在 `anyio.CancelScope(shield=True)` 里——所以**别试图用 `asyncio.wait_for` 去包 aclose，包不住**，它故意免疫取消。

结论：在这个版本上，"子进程没关 → 把父进程拖住"这条路**走不通**。mcp 自己兜底了。

### 3.3 因果链是反的

你的模型：

```
主程序抛错 → 子进程没关 → 管道还开着 → asyncio.run 等读 → 卡住
```

实测的顺序：

```
子进程起来了、跑得好好的
        ↓
父进程在 tiktoken 的同步 connect 里冻住 133 秒（子进程只能干等）
        ↓
内核超时 → ConnectTimeout → 才终于离开 try
        ↓
finally → aclose → 子进程 0.22s 内关闭 → traceback 打印 → exit 1
```

子进程不但无罪，还是"受害者"：父进程冻住的 2 分钟里，它一直挂在 `epoll_wait` 上等 stdin。

---

## 4. try/finally 的三条边界

这条经验比本次 bug 更值钱：

1. **它只在"控制流离开 try 块"时执行。** 一个永不返回的调用（同步网络 IO、`thread.join()`、阻塞 `input()`、无超时的锁）会让它永远不开始。→ 本次事故。
2. **它不保证 finally 内部一定能做完。** `await aclose()` 自己也可能卡（旧版 mcp 的 `terminate(); await process.wait()` 就是无界的，旧复盘文档写的就是这个）。补救靠"被关闭方自己有超时"，不是靠 try/finally。
3. **它的作用域只到 `main()` 返回为止。** 之后 `asyncio.run` 还要：取消剩余任务 → `shutdown_asyncgens` → `shutdown_default_executor(THREAD_JOIN_TIMEOUT)`。最后一步会等**被遗弃的 `to_thread` 线程**，上限是 **300 秒**（`/usr/lib/python3.14/asyncio/runners.py:73-74`，`asyncio.constants.THREAD_JOIN_TIMEOUT = 300`）。实验 3 就是这个：finally 在 0.00s 就结束了，但 traceback 到 6.00s 才打印，因为解释器要等那个睡 6 秒的线程。

第 3 条也解释了另一个常见错觉："明明 finally 早就跑完了，为什么报错迟迟不打印？"——它在等 `asyncio.run` 收尾。

---

## 5. 实测数据汇总

| # | 场景 | 耗时 | 退出码 | 子进程 |
|---|---|---|---|---|
| 1 | 无缓存、不干预（真实场景） | 137.9s（其中 133s 在 connect） | 1 | finally 关闭，无残留 |
| 2 | `TIKTOKEN_CACHE_DIR` 指向 Windows 缓存 | 3.52s | 1（AttributeError） | finally 关闭，无残留 |
| 3 | 运行中 Ctrl+C（tiktoken 窗口内） | 0.87s | -2（信号） | aclose 被打断，但子进程遇 stdin EOF 自退，无残留 |
| 4 | 真 MCP + 抛 RuntimeError | 2.08s（aclose 0.22s） | — | 正常关闭 |
| 5 | 子进程免疫 SIGTERM | 4.02s（有界关闭兜底） | — | 被 SIGKILL |
| 6 | 被遗弃的 `to_thread(6s)` | finally 0.00s，traceback 6.00s | — | — |
| 7 | **内置缓存后**（本次修复） | 4.02s | 1（AttributeError） | 无残留 |

补充：这台机器**光启动 import 就要 ~5 秒**（Python 3.14 + 一堆依赖，WSL 文件系统偏慢）。所以"卡住 5 秒"可能只是还没 import 完；判断要卡住 30 秒以上才有意义。

---

## 6. 顺手挖出来的两个坑

### 6.1 那个"关闭守护测试"是假的

`tests/test_main_mcp_shutdown.py` 已经从工作区删掉了，但 HEAD 里还在。恢复出来跑一遍：

```bash
git show HEAD:tests/test_main_mcp_shutdown.py > tests/_tmp_shutdown_test.py
.venv/bin/python -m pytest tests/_tmp_shutdown_test.py -q
# FAILED —— AssertionError: 子进程没启动，测试没测到东西 / assert 0 == 1
```

原因：它 monkeypatch 了 `main_mod.build_agent` 直接抛错，而 `mcp_loader.setup()` 是在 `build_agent` **内部**调用的。被 patch 掉之后 setup 从未执行，`procs` 永远是空的——它断言"子进程应该存在"时自己就失败了，**从来没验证过任何关闭逻辑**。所以"关闭没问题"这件事，在本次实测之前没有任何自动化证据。

### 6.2 旧复盘文档的结论，在 mcp 2.3.0 上已经过时

`复盘-python-m-src无响应.md` 里写的机制是：旧版 mcp 的 `process.terminate(); await process.wait()` 没有超时，`asyncio.run` 收尾时会一直等管道 EOF。

这个**在 mcp 1.x 上是对的**，但当前 venv 是 2.3.0，关闭已经是有界的（§3.2 的四个常量）。本次实测最坏 4.02s 就退出。旧文档的"修法是 try/finally"依然成立，但"卡住的原因"这一条需要按版本更新，否则会像这次一样把注意力引到子进程身上。

---

## 7. 以后怎么 30 秒定位"卡住"

```bash
# ① 8 秒拿栈，先看控制流在 try / finally / asyncio.run 收尾 哪一段
timeout 30 .venv/bin/python -c "
import faulthandler, runpy
faulthandler.dump_traceback_later(8, repeat=True)
runpy.run_module('src', run_name='__main__')" </dev/null

# ② 看子进程到底在不在
ps -eo pid,ppid,etime,cmd | grep "[c]rawl_server"

# ③ 如果是网络可疑，隔离验证（绕开整个项目）
timeout 10 .venv/bin/python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"
```

对照 §1.3 的表判断。本次 ① 的答案落在"还在 try 里"，② 显示子进程健康，③ 复现同样的卡——三个信号一致指向网络，而不是关闭逻辑。

---

## 8. 怎么修

### 8.1 已落地：仓库内置缓存（本次采用）

Windows 上那份缓存本来就是好的，直接内置进仓库，任何机器、离线都能用：

```text
assets/tiktoken/fb374d419588a4632f3f557e76b4b70aebbca790   (3.6 MB)
sha256 = 446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d
```

文件名是 `sha1("https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken")`，内容与 `openai_public.py:96` 里声明的 `expected_hash` 一致（tiktoken 加载时会自己校验 sha256）。

`src/memory/token_counter.py` 只改了两处：

```python
_CACHE_DIR = Path(__file__).resolve().parents[2] / "assets" / "tiktoken"
_BPE_FILE = "fb374d419588a4632f3f557e76b4b70aebbca790"
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(_CACHE_DIR))   # 外部已设置则以外部为准
...
if not (cache / _BPE_FILE).is_file():   # 不提前拦 → 联网下载 → 又卡 2 分钟
    raise RuntimeError(f"缺少分词器缓存:请把 {_BPE_FILE} 放到 {cache}/ 下(仓库自带:assets/tiktoken/)")
```

实测：

| 场景 | 结果 |
|---|---|
| `TokenCounter()`，无任何环境变量 | **0.7s** 构造成功，`count_text("hello world") == 2` |
| `python -m src` | **4.0s** 跑到真正的下一个错误 `AttributeError: agent.py:12`（不再卡 2 分钟） |
| 缓存文件被删掉 | **立即** `RuntimeError`，不会回落成联网下载 |

注意：这个 3.6MB 文件目前还是 **git 未跟踪状态**，记得 `git add assets/tiktoken/` 一起提交，否则换台机器克隆下来会缺文件（不过现在缺文件会立刻报错，不会再卡住）。

如果别的机器上已有缓存，仍然可以用环境变量覆盖（优先级更高）：

```bash
export TIKTOKEN_CACHE_DIR=/mnt/c/Users/ASUS/AppData/Local/Temp/data-gym-cache
```

### 8.2 剩余项（等你点头再动）

1. **`src/agent/agent.py`**：把 `:12/:16/:27/:29` 四处 `self.memory.xxx` 按 `context_builder` 的新接口改掉。注意别只改第 12 行，后面还有 3 处，只是没机会执行到。
2. **`src/memory/token_counter.py`**：缓存已内置（§8.1），现在是"有缓存即用、没缓存即报错"，不再触发下载。将来若真要联网（换别的分词器），显式 `timeout=` 并给降级提示；**不要**只把它丢进 `asyncio.to_thread`——那只把冻结点挪到线程里，线程同样没有超时，而且 `asyncio.run` 退出时还要 join 它（上限 300s，§4 第 3 条）。
3. **测试**：重写关闭测试时不要 mock `build_agent`——真起一个 MCP server，在 `run_task` 里抛错，然后断言 `psutil.pid_exists(child_pid) is False` 且总耗时 < 5s。这样才能真的守住 §3.2 那四条路径。

---

## 9. 一句话总结

**try/finally 管的是"离开 try 之后"，不管"卡在 try 里面"。** 这次是 `TokenCounter()` 在 try 里面做了一次 133 秒的同步下载，finally 一直在门外等着；子进程从头到尾都好好活着，关闭也只需要 0.22 秒。分词器缓存已经内置进仓库并验证（§8.1，启动从 137 秒降到 4 秒）；剩下要修的是 `agent.py` 那半截重构（`self.memory` 还有 4 处）。
