import logging
logger = logging.getLogger(__name__)
from ..protocol import AgentStateProtocol, TokenCounterProtocol
import copy

class Memory:
    def __init__(self,token_counter:TokenCounterProtocol,agentstate:AgentStateProtocol|None=None):
        #agentstate 传 None 时只做内存中的对话,不落历史(单元测试和临时会话用)
        self.messages = []
        self.token_counter = token_counter 
        self.agentstate = agentstate
   
    def check_messages(self):  #用集合,每个tool_call都有对应的id，tool message会回传这个id
        tool_call_ids=[]
        for message in reversed(self.messages):
            if message['role'] == 'assistant':     
                if message.get('tool_calls'):
                    for tool_call in message['tool_calls']:
                        tool_call_ids.append(tool_call['id'])
                    break
                else:    #如果是不带tool_call的消息,说明是最终回复,不触发检查逻辑
                    break
        if tool_call_ids:
            for message in reversed(self.messages):
                if message['role'] == 'tool':
                    if message['tool_call_id'] in tool_call_ids:
                        tool_call_ids.remove(message['tool_call_id'])
                if message['role'] == 'assistant':
                    break
        if tool_call_ids:
            for id in tool_call_ids:
                self.messages.append({'role':'tool','tool_call_id':id,'content':'此工具未能成功调用,请重新调用'})
        


    def add_system_msg(self,system = ''):
        self.messages.append({'role':'system','content':system})
        if self.agentstate is not None:
            self.agentstate.save_history(self.messages)
        logger.warning('初始保存了%s',self.messages)

    def add_user_msg(self,user_input:str) -> bool:
        if user_input == 'roleback':
            if len(self.messages) > 1 and self.agentstate is not None:
                self.messages = self.agentstate.load_history()
                logger.warning('此时列表状态%s',[message['role'] for message in self.messages])
                return True    #不把回滚消息添加到记忆列表
            else:
                print('无法回溯')
        logger.warning('保存了%s',[message['role'] for message in self.messages])
        self.messages.append({'role':'user','content':user_input})

    def add_tool_msg(self,tool_messages:list[dict]):
        token = self.token_counter.count_messages(self.messages)
        for message in tool_messages:
            if not message['content'] and message['content'] != '':
                logger.warning('此工具返回值不合法,id:%s',message['tool_call_id'])
                message['content'] = ''
        self.messages += tool_messages
        self.check_messages()   #在添加完之后检查是否有未回传的tool消息

    def add_ai_msg(self,ai_reply):   #直接传aimessage
        logger.info('正在填入ai消息')
        self.messages.append(ai_reply.model_dump())
        if not ai_reply.tool_calls and self.agentstate is not None:
            self.agentstate.save_history(self.messages)
      

    def get_messages(self):
        messages = copy.deepcopy(self.messages)  #这里如果用copy()或者self.messages[:]，只是复制了外层列表,里面的字典对象还是同一个,后续修改会影响到原来的对象,所以要用deepcopy
        logger.warning('传入的列表格式:%s',[message['role'] for message in messages])
        return messages

#RecursionError: maximum recursion depth exceeded
#我的压缩记忆方法和add_user_msg方法相互调用,造成栈溢出






#计算token
#ensure_ascii会将中文转义成unicode编码,如'你好'->'\u4f60\u597d'
#unicode编码会导致token量相比中文字符暴增
#正常发送请求,都是utf-8编码的真实中文

#为什么不把整条字典消息json.dumps直接计算token
#模型底层的tokenizer计算时不会把字典消息原样计算,而是转化成一串带有特殊控制符的文本流(大概长这样<|im_start|>user<|im_end|>你好<|im_end|>)
#直接用json字符串计算会因为很多括号,空格被算成额外的token
#键名如role，content是也不会被算成token,大模型通过底层占位符区分内容,角色
