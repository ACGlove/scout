from dataclasses import dataclass

from openai.types.chat import ChatCompletionMessage

from src.tool.contract import BaseTool


@dataclass(frozen=True)
class FakeConfig:
    root:str = '/tmp/scout_test'
    tavily_client:object = None

def make_tool(name = 'ehol',func=None,max_retry=0):
    return BaseTool(
        name = name,
        func = func,
        max_retry = max_retry,
        json_schema = {'type': 'function', 'function': {'name': name}}
    )

def ai_msg(content=None,tool_calls=None):
    return ChatCompletionMessage(
        role='assistant',
        content=content,
        tool_calls=tool_calls
    )

class FakeModel:  #假llm,按列表顺序吐出回答,记下调用次数
    def __init__(self,*replies):
        self.replies = list(replies)
        self.calls = 0

    async def chat(self,messages,tools,on_delta=None):
        self.calls += 1
        return self.replies.pop(0)

