import json
from src.protocol import ToolCall
from src.tool.contract import BaseTool
from ...protocol import HookManagerProtocol


class ArgsChecker:
    def __init__(self,tools:BaseTool,hooks:HookManagerProtocol):
        self.tools = tools
        self.hooks = hooks
        self.name_func = {
                    tool.name:tool.func for tool in self.tools
                }
        self.func_retry = {
            tool.name:tool.max_retry for tool in self.tools  #记录工具名映射最大重试次数
                }
        self.error_retry = {
            tool.name:0 for tool in self.tools
        }
        self.disabled_tools = []

    def check_tool_name(self,tool_calls:list[ToolCall],
                        tool_messages:list[dict]) -> None:
         for tool_call in reversed(tool_calls):
            tool_name = tool_call.name
            func = self.name_func.get(tool_name,None)
            if func is None:
                resp = self.hooks.trigger('tool_name_error',tool_call)
                tool_messages.append(resp)
                tool_calls.remove(tool_call)     #过滤掉没用的tool_call
         

    def check_tool_accept(self,tool_calls:list[ToolCall],
                               tool_messages:list[dict]
                               ) -> None:
        for tool_call in reversed(tool_calls):
            tool_name = tool_call.name
            if self.error_retry[tool_name] >= self.func_retry[tool_name]:
                resp = self.hooks.trigger('retry_limit',tool_call)
                tool_messages.append(resp)
                self.disabled_tools.append(tool_name)
                tool_calls.remove(tool_call)
               
    
    def check_tool_args(self,tool_calls:list[ToolCall],
                        tool_messages:list[dict],
                        ) -> None:   
        for tool_call in reversed(tool_calls):
            raw = tool_call.arguments or '{}'   #无参数的调用传空串或None,补成空字典
            try:
                tool_call.arguments = json.loads(raw)  #dict
            except Exception as e:
                self.error_retry[tool_call.name] += 1
                resp = self.hooks.trigger('retry_error',e,tool_call)
                tool_messages.append(resp)
                tool_calls.remove(tool_call)          


#bug:边遍历列表边删元素:for...remove
#for循环通过内部索引遍历列表,tool_calls = [a,b,c]
#如果a判定非法,删掉之后列表变为[b,c],由于列表前移,导致索引1指的是c,b被跳过
#倒序遍历能解决索引错位的bug