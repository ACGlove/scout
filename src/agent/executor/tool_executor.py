import logging
logger = logging.getLogger(__name__)
import inspect
import asyncio
from dataclasses import fields
from ...tool.contract import BaseTool
from ...protocol import HookManagerProtocol,ToolCall,ArgsCheckerProtocol,RetryManagerProtocol

class ToolExecutor:
    def __init__(self,tools:list[BaseTool],config,hooks:HookManagerProtocol,checker:ArgsCheckerProtocol,retry_manager:RetryManagerProtocol):
        self.config = config
        self.hooks = hooks
        self.tools = tools
        self.checker = checker
        self.retry_manager = retry_manager

    def get_config(self,func,tool_call:ToolCall,tool_args) -> dict:
        sig = inspect.signature(func)
        config_items = [(field.name,getattr(self.config, field.name)) for field in fields(self.config)]  #[()]  里面是元组
              #可接收ConfigContext对象
        for name, value in config_items:
            if name in sig.parameters:
                tool_args[name] = value
                logger.info('工具%s注入参数%s',tool_call.name,name)
        return tool_args
    

#dict.values()返回视图[1,2],无法使用列表方法，字典的取值改变，视图跟着变
    async def execute(self,tool_calls:list[ToolCall]) -> list[dict]:
        tool_messages = []
        self.checker.check_tool_calls(tool_calls,tool_messages)
        name_func = {
            tool.name:tool.func for tool in self.tools
        }
        if not tool_calls:
            return []
        tasks = []                #存线程对象和相关信息,便于定位
        for tool_call in tool_calls:
            tool_args = tool_call.arguments
            tool_id = tool_call.id
            tool_name = tool_call.name
            func = name_func.get(tool_name)
            tool_args=self.get_config(func,tool_call,tool_args)       #注入工具敏感参数,例如root,apikey
            #把任务收集起来,to_thread会自己使用线程池,不用手动创建
            logger.warning('正在加入工具%s',tool_name)
            tasks.append((asyncio.to_thread(func,**tool_args),tool_call,tool_name) if not inspect.iscoroutinefunction(func) else (func(**tool_args),tool_call,tool_name))
            #同步和异步工具都按关键字参数调用;mcp 的包装函数自己闭包住工具名,不需要executor特判  
        logger.warning('任务:%s',[task[2] for task in tasks])
        #解包协程对象列表传入,result里是协程任务的顺序
        result = await asyncio.gather(*[task[0] for task in tasks],return_exceptions = True)   #并发收集执行结果,把结果打包成列表
        
        for (_,tool_call,_),res in zip(tasks,result):
            if isinstance(res,Exception):
                resp = self.hooks.trigger('retry_error',res,tool_call)    #异常在这里被转成钩子返回的消息
                self.retry_manager.add_retry_name(tool_call.name)  #重试次数增加
                tool_messages.append(resp)
            else:
                self.retry_manager.retry_clear(tool_call.name)    #成功一次就清零,偶发失败不该攒到上限
                tool_messages.append({'role':'tool','tool_call_id':tool_call.id,'content':res})
        return tool_messages


    def get_schema(self) -> list[dict]:
        disabled=set(self.retry_manager.get_disabled_tools())    #避免反复加入禁用列表
        return [tool.json_schema for tool in self.tools if tool.name not in disabled]


#如果用线程池的submit和result执行拿到任务会有以下问题:
#通过for循环拿结果的时候是按顺序拿的,如果第一个卡了10秒就得等10秒才能拿到后面的结果
#如果用await协程,就会优先拿到先返回的结果,最后总耗时还是10秒,但是短耗时操作已经先处理了
#协程的gather是监听器,谁返回结果了就拿谁的结果