@echo off
rem 本地 Dify 代理：把 localhost:80 转发到 WSL 内 Dify（需要系统 PATH 中有 python，或设置 DSH_PYTHON）
start "" /b python "%~dp0dify_proxy.py" 80 %1 80
