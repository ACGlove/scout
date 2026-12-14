
from src.memory.memory import Memory
from src.memory.token_counter import TokenCounter

token_counter = TokenCounter()

def test_add_user_msg_with_roleback():

    memory = Memory(token_counter=token_counter)
    memory.messages = [
        {'role': 'user', 'content': 'loop1'},
        {'role': 'assistant', 'content': 'loop1'},
        {'role': 'user', 'content': 'loop2'},
        {'role': 'assistant', 'content': 'loop2'}
    ]
    memory.add_user_msg('rollback')
    assert len(memory.messages) == 2  # The messages should remain unchanged
    assert memory.messages[-1]['role'] == 'assistant'
    assert memory.messages[-2]['content'] == 'loop1'
    for message in memory.messages:
        assert message['content'] != 'rollback'

#1user 2user assis user
def test_unable_rollback():
    memory = Memory(token_counter=token_counter)
    memory.messages = []
    memory.add_user_msg('rollback')
    assert len(memory.messages) == 0  # The messages should remain unchanged