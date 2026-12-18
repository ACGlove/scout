import json

from src.protocol import ToolCall
from src.tool.contract import BaseTool

from ...protocol import HookManagerProtocol, RetryManagerProtocol


class ArgsChecker:
    def __init__(self,tools:list[BaseTool],hooks:HookManagerProtocol,retry_manager:RetryManagerProtocol):
        self.retry_manager = retry_manager
        self.tools = tools
        self.hooks = hooks
        self.tools_dict = {
            tool.name:tool for tool in tools
        }
        

    def check_tool_name(self,tool_calls:list[ToolCall],
                        tool_messages:list[dict]) -> None:
         for tool_call in reversed(tool_calls):
            tool_name = tool_call.name
            tool = self.tools_dict.get(tool_name,None)
            if tool is None:
                resp = self.hooks.trigger('tool_name_error',tool_call)
                tool_messages.append(resp)
                tool_calls.remove(tool_call)     #过滤掉没用的tool_call
         

    def check_tool_accept(self,tool_calls:list[ToolCall],
                               tool_messages:list[dict]
                               ) -> None:
        for tool_call in reversed(tool_calls):
            tool_name = tool_call.name
            if tool_name in self.retry_manager.get_disabled_tools():
                resp = self.hooks.trigger('retry_limit',tool_call)
                tool_messages.append(resp)
                tool_calls.remove(tool_call)
               
    
    def check_tool_args(self,tool_calls:list[ToolCall],
                        tool_messages:list[dict],
                        ) -> None:   
        for tool_call in reversed(tool_calls):
            raw = tool_call.arguments or '{}'   #无参数的调用传空串或None,补成空字典
            try:
                tool_call.arguments = json.loads(raw)  #dict
            except Exception as e:    #noqa: BLE001
                self.retry_manager.add_retry_name(tool_call.name)
                resp = self.hooks.trigger('retry_error',e,tool_call)
                tool_messages.append(resp)
                tool_calls.remove(tool_call)

    def check_tool_calls(self,tool_calls:list[ToolCall],
                            tool_messages:list[dict],
                            ) -> list[ToolCall]:      #对外只暴露这一个接口
        self.check_tool_name(tool_calls,tool_messages)
        self.check_tool_accept(tool_calls,tool_messages)
        self.check_tool_args(tool_calls,tool_messages)   


#bug:边遍历列表边删元素:for...remove
#for循环通过内部索引遍历列表,tool_calls = [a,b,c]
#如果a判定非法,删掉之后列表变为[b,c],由于列表前移,导致索引1指的是c,b被跳过
#倒序遍历能解决索引错位的bug