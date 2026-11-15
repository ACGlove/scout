from src.agent.executor.checker import ArgsChecker
from src.hooks.hook_manager import HookManager
from src.tool.plugins_loader import PluginsLoader
from src.agent.converter import ToolCall as TC
from src.agent.executor.retry_manager import RetryManager

hooks = HookManager()
hooks.register()
tool_loader = PluginsLoader()
tools = tool_loader.load_plugins()   #list[BaseTool]
retry_manager = RetryManager(
    tools=tools
)
checker = ArgsChecker(
        tools=tools,
        hooks=hooks,
        retry_manager=retry_manager
    )

#tool_calls,[]
def test_check_tool_call_sucess_return():     #测试有没有过滤不合法的tool_call
    tool_messages = []
    tool_calls = [
        TC(name = 'fake_name',arguments = '{"args":"args"}',id = 'hs'),     #错误名字
        TC(name = 'read_file',arguments = '{"args1":"args1"}',id = 'hd'),    #正确
        TC(name = 'read_file',arguments = "{'args2':'wrong_args'}",id = 'hsa'),       #错误arg,正常json需要单引号包裹,键值用双引号包裹
        TC(name = 'run_command',arguments = '{"arg":"arg"}',id = 'hf')
    ]
    checker.check_tool_calls(
        tool_calls=tool_calls,
        tool_messages=tool_messages
    )
    assert len(tool_calls) == 2  #只剩两个
    assert tool_calls[0].id == 'hd'
    assert len(tool_messages) == 2      #回传错误消息,正确的tool_call会等到工具执行拿到结果后填进tool_messages
    for tool_call in tool_calls:
        assert isinstance(tool_call.arguments,dict)      #把ToolCall里面的字段改成了dict

        
    
