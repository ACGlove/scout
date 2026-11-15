
from ...tool.contract import BaseTool


class RetryManager:
    def __init__(self,tools:list[BaseTool]):
        self.retry_name = []
        self.tools_dict = {
            tool.name:tool for tool in tools
        }
        self.error_retry = {
            tool.name:0 for tool in tools
        }
        self.disabled_tools = []

    def add_retry_name(self,name:str):
        if name not in self.disabled_tools:
            self.retry_name.append(name)
            self.error_retry[name] += 1
            if self.error_retry[name] > self.tools_dict[name].max_retry:
                self.disabled_tools.append(name)

    def insert_messages(self) -> str:
        messages = f'以下工具需要重新调用:{self.retry_name}' if self.retry_name else ''
        return messages

    def retry_clear(self,name):
        self.error_retry[name] = 0
        

    def get_disabled_tools(self) -> list[str]:
        return self.disabled_tools

    
