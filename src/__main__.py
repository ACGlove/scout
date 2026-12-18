import logging  #配置在业务import之前，不然导入文件时运行的代码没法记录日志

logging.basicConfig(
                    format='%(asctime)s %(levelname)s %(name)s: %(message)s',     #分别为时间，级别,名字，信息
                    filename='./record.log',
                    encoding='utf-8',
                    filemode='w')  #覆盖式
logger = logging.getLogger(__name__)  #起名字，直接用文件名
# logging.getLogger('mutiagent.deps').setLevel(logging.DEBUG)   #给某个特定模块降级日志
LEVELS = {                                                
    'src.tool.plugins.search':        logging.DEBUG,        
    'src.agent.agent':     logging.DEBUG,
    'src.agent.tool_executor':      logging.INFO,         
    'src.tool.plugins.edit_file':    logging.INFO,     
    'src.tool.plugins.read_file':     logging.INFO,
    'src.tool.plugins.get_filepath':    logging.INFO,
    'src.tool.plugins.run_command':     logging.INFO
}
for name, lv in LEVELS.items():
    logging.getLogger(name).setLevel(lv)

import asyncio

from .agent.agent import Agent
from .agent.config_context import ConfigContext
from .agent.converter import OpenaiConverter
from .agent.executor.checker import ArgsChecker
from .agent.executor.retry_manager import RetryManager
from .agent.executor.tool_executor import ToolExecutor
from .deps import OpenAIClient
from .hooks.hook_manager import HookManager
from .memory.context_builder import ContextBuilder
from .memory.memory import Memory
from .memory.token_counter import TokenCounter
from .tool.mcp_tool.mcp_manager import McpLoader
from .tool.plugins_loader import PluginsLoader
from .tool.plugins_manager import ToolManager


def build_LLM():
    LLM = OpenAIClient()
    return LLM

async def build_tools(mcp_loader):
    plugins_loader=PluginsLoader()
    tool_manager=ToolManager(plugins_loader = plugins_loader,
                            mcp_loader = mcp_loader)
    await mcp_loader.setup()
    tools = await tool_manager.get_tools()
    return tools

def build_memory():
    token_counter = TokenCounter()
    memory=Memory(
            token_counter = token_counter
        )
    return memory


def build_context_builder(LLM,retry_manager,memory):
    token_counter = TokenCounter()
    context_builder = ContextBuilder(
            memory = memory,
            model = LLM,
            retry_manager = retry_manager,
            token_counter = token_counter,
            max_token = 50000
        )
    return context_builder

def build_execuotr(tools,retry_manager):
    config_context=ConfigContext()
    hooks = HookManager()
    hooks.register()
    
    checker = ArgsChecker(
            tools = tools,
            hooks = hooks,
            retry_manager = retry_manager
        )
    executor = ToolExecutor(tools = tools,   #get_tools 里要 await mcp 的 load_tools,所以它也是协程
                        config = config_context,
                        hooks = hooks,
                        checker = checker,
                        retry_manager =retry_manager
                        )
    return executor

def build_converter():
    converter = OpenaiConverter()
    return converter
    


async def build_agent(mcp_loader):
    tools = await build_tools(mcp_loader)
    retry_manager = RetryManager(
        tools = tools
    )
    memory = build_memory()
    LLM = build_LLM()
    context_builder = build_context_builder(
        LLM = LLM,
        retry_manager = retry_manager,
        memory = memory
    )
    executor = build_execuotr(
        tools = tools,
        retry_manager = retry_manager
    )
    
    agent=Agent(
        model = LLM,
        context_builder = context_builder,
        executor = executor,
        converter = build_converter(),
        memory = memory
    )
    return agent



async def main():          #定义在模块层,测试才能 import 进来;写在 if __name__ 里面就永远测不到
    mcp_loader = McpLoader()
    
    try:                       #必须放在 try/finally 里:mcp 子进程没关掉时 asyncio.run 收尾会一直等,异常信息也不会打印出来
        agent = await build_agent(mcp_loader)                
        session_id = int(input('请输入session_id --> '))
        await agent(session_id = session_id)
    finally:
        await mcp_loader.stack.aclose()  #关闭mcp服务


if __name__=='__main__':
    asyncio.run(main())   #不管 main() 是正常结束还是抛异常，都先执行收尾——>退出前把所有后台任务停掉、等它们真正结束
    #收尾卡在了子进程没结束,因为没有用try,finally让stack.aclose()正常关闭管道,子进程
        
    
    
# task = asyncio.create_task(mcp_loader.setup())   #create_task创建了新的任务：启动mcp
#但是外部资源的打开和关闭必须在同一个任务下,所以报了以下错误,且setup和build_agent必须串行等待,build_agent(mcp_loader)不能用create_task,这样
#RuntimeError: Attempted to exit cancel scope in a different task than it was entered in
#await func()不算创建新任务,直接在当前协程执行
# gather和create_task一定会创建新任务    
   