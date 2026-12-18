import json
from pathlib import Path

import pytest

from src.memory.sessionmanager import SessionManager


@pytest.mark.asyncio
async def test_save_session_success(tmp_path):
    sessionmanager = SessionManager()
    sessionmanager.dir_path = Path(tmp_path)
    messages=[
                {'role':'user','content':'hello'},
                {'role':'assistant','content':'hello'},
                {'role':'user','content':'hi'}
            ]
    await sessionmanager.save_session(
        session_id=1,
        messages=messages,
        prompt='aaa'
    )
    path = sessionmanager.dir_path / '1.json'
    assert path.exists()
    with open(path,'r',encoding='utf-8') as f:
        data = json.loads(f.read())
        assert data['messages'] == messages

@pytest.mark.asyncio
async def test_load_session_success_fix_wrong_message(tmp_path):
    sessionmanager = SessionManager()
    sessionmanager.dir_path = Path(tmp_path)
    messages=[
        {'role':'user','content':'hello'},
        {'role':'assistant','content':'hello','tool_calls':[{'id':'1','type':'function','function':{'name':'foo','arguments':'{}'}}]},
    ]
    await sessionmanager.save_session(
        session_id=1,
        messages=messages,
        prompt='aaa'
    )
    result = await sessionmanager.load_session(1)
    assert isinstance(result, dict) 
    assert result['messages'][:-1] == messages
    assert result['messages'][-1]['content'] == '对话中断了,继续执行未执行的工具'

                                           
