import pytest
from types import SimpleNamespace
from src.memory.context_builder import ContextBuilder
from src.memory.memory import Memory
from src.agent.executor.retry_manager import RetryManager
from src.memory.token_counter import TokenCounter
from src.tool.plugins_loader import PluginsLoader
plugins_loader = PluginsLoader()
token_counter = TokenCounter()

retry_manager = RetryManager(plugins_loader.load_plugins())



class FakeModel:
    def __init__(self):
        self.model_name = 'fakemodel' 
    async def chat(self,messages,tools=[],on_delta=False):
        return SimpleNamespace(content = 'history')
@pytest.mark.asyncio
async def test_no_split_messages_return():
    memory = Memory(token_counter)
    memory.add_system_msg('test1')
    memory.add_user_msg('hello')
    memory.messages.append({'role':'assistant','content':'sssd'})

    context_builder = ContextBuilder(
        model = FakeModel(),
        memory = memory,
        token_counter = token_counter,
        max_token = 34555,
        retry_manager = retry_manager
    )
    resp = await context_builder.build_context('拼接消息')
    assert len(resp) == 3
    assert '拼接消息' in resp[0]['content']
    assert memory.messages == [{'role':'system','content':'test1'},
                               {'role':'user','content':'hello'},
                               {'role':'assistant','content':'sssd'}]   #原消息列表不变
@pytest.mark.asyncio
async def test_split_messages_return():
    memory = Memory(token_counter)
    memory.add_system_msg('test1')
    memory.add_user_msg('hello')
    memory.messages.append({'role':'assistant','content':'sssd'})

    retry_manager.add_retry_name('read_file')    #加一个重试工具,看能不能成功把重试消息拼接
    context_builder = ContextBuilder(
            model = FakeModel(),
            memory = memory,
            token_counter = token_counter,
            max_token = 0,
            retry_manager = retry_manager
        )
    result = await context_builder.build_context('')
    assert len(result) == 2      #只保留摘要和system消息
    assert result[-1]['role'] == 'assistant'
    assert '以下工具需要重新调用' in result[0]['content']   #重试消息拼接进system消息

@pytest.mark.asyncio
async def test_after_split_keep_user_message():
    memory = Memory(token_counter)
    memory.add_system_msg('test1')
    memory.add_user_msg('hello')
    memory.messages.append({'role':'assistant','content':'sssd'})
    memory.add_user_msg('ddd')
    context_builder = ContextBuilder(
                model = FakeModel(),
                memory = memory,
                token_counter = token_counter,
                max_token = 0,
                retry_manager = retry_manager
            )
    result = await context_builder.build_context('')
    assert len(result) == 3
    assert result[-1]['role'] == 'user'
    assert result[-1]['content'] == 'ddd'





    
    
    

    
 






