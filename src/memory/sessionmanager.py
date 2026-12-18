import logging

logger = logging.getLogger(__name__)

import json
from pathlib import Path

import aiofiles
import aiofiles.os

from ..config import get_env


class SessionManager:
    def __init__(self):
        self.dir_path = Path(get_env('SESSION_PATH'))

    async def save_session(self,session_id:int,messages:list[dict],prompt:str):
        data = {
            'session_id':session_id,
            'messages':messages,
            'system_prompt':prompt,
        }
        async with aiofiles.open(self.dir_path / f'{session_id}.json','w',encoding='utf-8') as f:
            json_str = json.dumps(data,ensure_ascii=False,indent=2)
            await f.write(json_str)

    async def load_session(self,session_id:int) -> dict | None:
        path = self.dir_path / f'{session_id}.json'
        if not await aiofiles.os.path.exists(path):
            logger.warning("会话不存在")
            return None
        else:
            async with aiofiles.open(path,'r',encoding='utf-8') as f:
                content = await f.read()
                session = json.loads(content)
                if session.get('messages')[-1]['role'] == 'assistant' and session.get('messages')[-1].get('tool_calls'):
                    session.get('messages').append({'role':'user','content':'对话中断了,继续执行未执行的工具'})
                return session

    async def delete_session(self,session_id:int):
        path = self.dir_path / f'{session_id}.json'
        try:
            await aiofiles.os.remove(path)
        except FileNotFoundError:
            logger.warning('会话id不存在')
