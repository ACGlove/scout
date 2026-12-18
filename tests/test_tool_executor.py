import pytest

from src.agent.converter import ToolCall as TC
from src.agent.executor.checker import ArgsChecker
from src.agent.executor.retry_manager import RetryManager
from src.agent.executor.tool_executor import ToolExecutor
from src.hooks.hook_manager import HookManager

from .fake import FakeConfig, make_tool

hooks = HookManager()
hooks.register()
async def tool3(x,y):
    return x*y
def tool2(x,y):
    raise RuntimeError('测试')
tools = [
    make_tool(name = 'tool1',func = lambda x,y:x+y,max_retry = 2),        #正常的工具
    make_tool(name = 'tool2',func = tool2,max_retry = 4),    #抛出错误无法修复的工具
    make_tool(name = 'tool3',func = tool3,max_retry = 2)    #异步工具函数
]
retry_manager = RetryManager(
    tools=tools
)
checker = ArgsChecker(
        tools=tools,
        hooks=hooks,
        retry_manager=retry_manager
    )
config  = FakeConfig()

@pytest.mark.asyncio
async def test_tool_execute_success_return():
    tool_calls = [
        TC(name = 'tool1',arguments = '{"x":1,"y":2}',id = 'aaaa'),
        TC(name = 'tool2',arguments = '{"x":1,"y":2}',id = 'bbbb'),
        TC(name = 'tool3',arguments = '{"x":1,"y":2}',id = 'cccc')
    ]
    executor = ToolExecutor(
        tools = tools,
        config = config,
        hooks = hooks,
        checker = checker,
        retry_manager=retry_manager
    )
    result = await executor.execute(tool_calls = tool_calls)
    #execute 返回的是 tool 消息(dict),不是原始结果,异常已经被 retry_error 钩子转成消息了
    assert [m['tool_call_id'] for m in result] == ['aaaa','bbbb','cccc']
    assert result[0]['content'] == 3            #tool1: 1+2
    assert result[2]['content'] == 2            #tool3(异步): 1*2
    assert '工具调用失败' in result[1]['content']