import logging

logger = logging.getLogger(__name__)

from prompt_toolkit import PromptSession

from ..memory.sessionmanager import SessionManager
from ..protocol import (
    ContextBuilederProtocol,
    LLMProvider,
    MemoryProtocol,
    OpenaiConverter,
    ToolExecutorProtocol,
)


class Agent:
    def __init__(
        self,
        model: LLMProvider,
        context_builder: ContextBuilederProtocol,
        executor: ToolExecutorProtocol,
        converter: OpenaiConverter,
        memory: MemoryProtocol,
        max_step=25,
    ):
        self.max_step = max_step
        self.memory = memory
        self.context_builder = context_builder
        self.executor = executor
        self.model = model
        self.converter = converter
        self.cli_session = PromptSession()
        self.session_manager = SessionManager()

    async def init_session(self,session_id:int) -> dict | None:
        session = await self.session_manager.load_session(session_id)
        if session:
            self.memory.change_messages(session.get('messages'))
            return session
        else:
            return False

    async def user_input(self,session_id:int,system:str) -> bool | str:
        user_input = await self.cli_session.prompt_async('请输入指令--> ')
        if user_input == 'exit':
            await self.session_manager.save_session(
                session_id = session_id,
                messages = self.memory.get_messages(),
                prompt = system
            )
            return False
        else:
            return user_input


    async def __call__(self,session_id:int):
        session = await self.init_session(session_id)
        if not session: #是新会话
            system = await self.cli_session.prompt_async('请输入prompt--> ')
        else:
            system = session.get('system_prompt')
        while True:
            try:
                user_input = await self.user_input(session_id = session_id,system = system)
                if not user_input:
                    break
                resp = self.memory.add_user_msg(user_input=user_input)
                if resp:  # 判断有没有回滚
                    continue    #回滚就跳转到下一轮循环,不再执行下面的代码
                for i in range(self.max_step):
                    logger.info("正在发送请求")
                    # to_thread 只负责"在别的线程里调用"，函数在这里被提前执行就等于没用:必须传函数本身+参数
                    aimsg = await self.model.chat(  # 函数,参数,必须传函数本身+参数,不能传协程对象,否则会报错
                        messages=await self.context_builder.build_context(
                            system
                        ),  # 动态拼接,防止角色定位丢失
                        tools=self.executor.get_schema(),
                        on_delta=True,  # 开启流式打印
                    )
                    logger.info("请求成功")
                    self.memory.add_ai_msg(aimsg)
                    tool_messages = await self.executor.execute(
                        tool_calls=self.converter.convert(aimsg)
                    )  # run里面传协程对象,必须加(),run会创建事件循环,结束后销毁,放在for循环里相当于反复创建和销毁,性能上有损失
                    self.memory.add_tool_msg(tool_messages)
                    if tool_messages:  # 工具消息
                        continue
                    else:
                        await self.session_manager.save_session(
                            session_id = session_id,
                            messages = self.memory.get_messages(),
                            prompt = system
                        )
                        break
            except KeyboardInterrupt:
                await self.session_manager.save_session(
                    session_id = session_id,
                    messages = self.memory.get_messages(),
                    prompt = system
                )
                break

        


# 报错码422，传入字段不合法
# 有行为无状态的做成函数
# 有行为有共享状态的做成类
# 只有状态的可以用dataclass
