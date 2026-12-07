from ..config import get_env
from ..config import get_env_int

PROMMPT = f'''你当前工作路径为./,传入路径统一使用相对路径
不允许在命令行工具或者读写文件的工具中传入超出工作区的路径
\n'''