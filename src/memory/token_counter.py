import logging
logger = logging.getLogger(__name__)
import json
import tiktoken



class TokenCounter:
    def __init__(self):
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
        
