from src.memory.history_state import AgentState
from src.memory.memory import Memory
from src.memory.token_counter import TokenCounter

agentstate = AgentState()
token_counter = TokenCounter()

def test_add_user_msg_with_roleback():

    memory = Memory(token_counter=token_counter, agentstate=agentstate)
    memory.messages = [
        {'role': 'user', 'content': 'loop1'},
        {'role': 'assistant', 'content': 'loop1'},
        {'role': 'user', 'content': 'loop2'},
        {'role': 'assistant', 'content': 'loop2'}
    ]
    memory.agentstate.history = [[{'role': 'user', 'content': 'loop1'},{'role': 'assistant', 'content': 'loop1'},],[{'role': 'user', 'content': 'loop1'},{'role': 'assistant', 'content': 'loop1'},{'role': 'user', 'content': 'loop2'}]]
    # Simulate a roleback command
    memory.add_user_msg('roleback')
    assert len(memory.messages) == 2  # The messages should remain unchanged
    assert memory.messages[-1]['role'] == 'assistant'
    assert memory.messages[-2]['content'] == 'loop1'
    assert len(memory.agentstate.history) == 1


#1user 2user assis user