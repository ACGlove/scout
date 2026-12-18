from types import SimpleNamespace

from src.agent.converter import OpenaiConverter, ToolCall


def make_fake_tool_call(name:str,arguments:str):
    return SimpleNamespace(
        id = 'aaa',
        function = SimpleNamespace(name = name,arguments = arguments)
    )


def make_fake_aimsg(content = None):
    return SimpleNamespace(
        role = 'assistant',
        tool_calls = [make_fake_tool_call(name = 'toola',arguments = '{"arg":"arg"}')],
        content = content
    )

def test_convert_success_return_tool_calls(): 
    converter = OpenaiConverter()
    resp = converter.convert(make_fake_aimsg())  
    assert isinstance(resp,list)  
    assert all(isinstance(tool_call,ToolCall) for tool_call in resp)

