# ChemAI 后端

最小 FastAPI 项目，使用 Python 3.12。

在本目录下使用 PowerShell 执行：

```powershell
# 首次安装或重建环境
python -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install -r requirements.txt --index-url https://pypi.org/simple

# 启动开发服务（无需激活虚拟环境）
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

接口：`GET http://127.0.0.1:8000/`

返回：

```json
{"message": "ChemAI API is running"}
```

交互式 API 文档：<http://127.0.0.1:8000/docs>。
