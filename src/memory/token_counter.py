import logging

logger = logging.getLogger(__name__)
import json
import os
from pathlib import Path

import tiktoken

#tiktoken 首次使用 o200k_base 会联网下载 BPE 文件,缓存名是下载地址的 sha1;没缓存又没网时会卡在内核 connect 上约 2 分钟
#仓库自带这份缓存(assets/tiktoken),离线可用;如果外部已设置 TIKTOKEN_CACHE_DIR,以外部为准
_CACHE_DIR = Path(__file__).resolve().parents[2] / "assets" / "tiktoken"
_BPE_FILE = "fb374d419588a4632f3f557e76b4b70aebbca790"
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(_CACHE_DIR))



class TokenCounter:
    def __init__(self):
        cache = Path(os.environ["TIKTOKEN_CACHE_DIR"])
        if not (cache / _BPE_FILE).is_file():   #不提前拦就会退化成"联网下载->卡住2分钟",报错比卡住好
            raise RuntimeError(f"缺少分词器缓存:请把 {_BPE_FILE} 放到 {cache}/ 下(仓库自带:assets/tiktoken/)")
        self.enc = tiktoken.get_encoding('o200k_base')   #分词器:将字符串切分成模型认识的最小单位:token

    def count_messages(self,messages):
        total_token = 0
        token_pre = 4     #每条消息里都会隐式添加一些特殊符号
        for msg in messages:
            total_token += token_pre  #每条消息的固定开销
            total_token += len(self.enc.encode(msg.get('role','')))  #计算role的token
            total_token += len(self.enc.encode(str(msg.get('content',''))))
            if 'tool_calls' in msg:
                total_token += len(self.enc.encode(json.dumps(msg['tool_calls'],ensure_ascii=False)))    
            if 'tool_call_id' in msg:
                total_token += len(self.enc.encode(str(msg['tool_call_id'])))
        total_token += 2 #对话结尾的固定开销
        return total_token

    def count_text(self,text):
        text_token = len(self.enc.encode(text))
        return text_token
        
