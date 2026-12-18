import importlib.util
import textwrap

from src.tool import plugins_loader
from src.tool.plugins_loader import PluginsLoader


def test_loader_tools_success(tmp_path, monkeypatch):
    loader = PluginsLoader()
    paths = ['a.py','b.py','c.py','d.txt']
    for path in paths:
        p = tmp_path / path
        p.touch()     #创建空文件
    a_path = tmp_path / 'a.py'
    text = textwrap.dedent('''         #消除多余缩进
from src.tool.contract import BaseTool
fake_tool = BaseTool(name='fake',func=lambda x:x,json_schema='{"args":"args"}',max_retry=4)''').strip()
    a_path.write_text(text)

    #loader 用 import_module 导入包内插件;tmp_path 不在包内,所以这里按文件路径(spec)执行,
    #再把模块交给 loader —— 扫描/过滤/收集插件的逻辑照常被测到
    class PathImport:
        @staticmethod
        def import_module(name, package=None):
            full = f'{package}.{name[1:]}' if name.startswith('.') and package else name.lstrip('.')
            file_path = tmp_path / (full.rsplit('.', 1)[-1] + '.py')
            spec = importlib.util.spec_from_file_location(file_path.stem, file_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module

    monkeypatch.setattr(plugins_loader, 'importlib', PathImport)   #替换 loader 里的 importlib 引用

    modules = [module.__name__ for module in loader.load_module(tmp_path)]
    assert len(modules) == 3
    assert 'd' not in modules   #过滤掉非py文件
    tools = loader.load_plugins(tmp_path)
    assert len(tools) == 1
    assert tools[0].name == 'fake'