ruff check src tests           # 只查指定目录
ruff check --select I .        # 只跑某类规则（I = import 排序）
ruff check --statistics .      # 按规则统计违规条数，决定先修哪类
ruff rule UP038               # 看某条规则的详细说明
ruff check --watch .          # 改文件时自动重跑