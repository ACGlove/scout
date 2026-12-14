import logging

logger = logging.getLogger(__name__)


from ..protocol import TokenCounterProtocol


class Memory:
    def __init__(self,token_counter:TokenCounterProtocol):
        #agentstate 传 None 时只做内存中的对话,不落历史(单元测试和临时会话用)
        self.messages = []
        self.token_counter = token_counter 
   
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
                if message['role'] == 'tool':  # noqa: SIM102
                    if message['tool_call_id'] in tool_call_ids:
                        tool_call_ids.remove(message['tool_call_id'])
                if message['role'] == 'assistant':
                    break
        if tool_call_ids:
            for id in tool_call_ids:
                self.messages.append({'role':'tool','tool_call_id':id,'content':'此工具未能成功调用,请重新调用'})

    def rollback(self,messages:list[dict]):
        have_usermsg = False
        for i,message in enumerate(reversed(messages),start=1):
            if message['role'] == 'user':
                user_index = -i
                have_usermsg = True
                break
        if have_usermsg:
            self.change_messages(messages[0:user_index])
        else:
            print('无法回溯')
            logging.warning('用户发起了无法回溯的请求')  # noqa: LOG015
        
    def add_user_msg(self,user_input:str) -> bool:
        if user_input == 'rollback':
            self.rollback(self.messages)
            logger.warning('此时记忆列表形状为:%s',[message['role'] for message in self.messages])
            return True
        logger.warning('保存了%s',[message['role'] for message in self.messages])
        self.messages.append({'role':'user','content':user_input})
        return False   #没有回滚,继续执行下面的代码
        
    def add_tool_msg(self,tool_messages:list[dict]):
        for message in tool_messages:
            if not message['content'] and message['content'] != '':
                logger.warning('此工具返回值不合法,id:%s',message['tool_call_id'])
                message['content'] = ''
        self.messages += tool_messages
        self.check_messages()   #在添加完之后检查是否有未回传的tool消息

    def add_ai_msg(self,ai_reply):   #直接传aimessage
        logger.info('正在填入ai消息')
        self.messages.append(ai_reply.model_dump())   
      
    
    def get_messages(self):
        return self.messages

    def change_messages(self,messages:list[dict]):
        self.messages = messages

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
