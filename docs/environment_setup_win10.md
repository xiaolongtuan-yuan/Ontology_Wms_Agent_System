# WMS 语义化智能仓储 Agent — Windows 10 环境搭建指南

> 版本：v1.0 ｜ 适用系统：Windows 10（64 位）
> 项目根目录：`wms_system\`
> 说明：本指南为 Win10 专属版本，与 Linux/macOS 版在**命令语法、路径写法、环境变量设置、Python 安装方式**上有差异，请以本文为准。

---

## 1. 环境总览（Win10 版）

| 组件 | 技术选型 | Win10 安装方式 |
|------|----------|----------------|
| Python | ≥ 3.10（建议 3.12） | python.org 安装包 或 Microsoft Store |
| Node.js | ≥ 18（React 前端需要） | nodejs.org LTS 安装包 |
| 知识图谱 | NetworkX | pip |
| Agent 引擎 | LangGraph | pip |
| LLM 推理 | DeepSeek API（OpenAI 兼容） | pip + API Key |
| API 服务 | FastAPI + Uvicorn | pip |
| 前端 | React 18 + Vite 5（`frontend_web/`） | npm |

> 全系统数据内存化，**不依赖 Docker / Neo4j / 外部数据库**，Win10 单机即可完整运行。

---

## 2. 第一步：安装 Python（3.10+）

### 方式 A：官网安装包（推荐）

1. 打开 https://www.python.org/downloads/windows/
2. 下载 **Python 3.12.x**（64-bit installer）
3. 运行安装包，**务必勾选**：
   - ✅ `Add python.exe to PATH`（最关键的一步！）
   - ✅ `Install pip`
4. 安装完成后**重启命令行**，验证：

```bat
python --version
pip --version
```

> 若 `python` 命令无效但 `py` 有效，说明 PATH 未生效，可全程用 `py` 代替：
> ```bat
> py --version
> py -m pip --version
> ```

### 方式 B：Microsoft Store

```bat
:: 打开 Microsoft Store 搜索 "Python 3.12" 安装即可
:: 安装后自带 PATH 配置
```

---

## 3. 第二步：安装 Node.js（React 前端需要）

1. 打开 https://nodejs.org/ （下载 **LTS 版**，当前为 20.x 或 22.x）
2. 运行安装包，一路 Next（默认勾选 PATH 即可）
3. 验证：

```bat
node --version
npm --version
```

> 如果只想跑后端 API 不需要前端页面，可以跳过本步骤。

---

## 4. 第三步：解压项目 + 创建虚拟环境

将 `wms_system` 项目拷贝到本地，例如 `C:\wms_system`，然后：

```bat
cd C:\wms_system

:: 创建虚拟环境
python -m venv .venv

:: 激活虚拟环境（Win10 专属语法！）
.venv\Scripts\activate
```

激活成功后命令行前会出现 `(.venv)` 前缀。

> ⚠️ 如果提示"禁止运行脚本"（PowerShell 默认策略）：
> ```powershell
> # 以管理员身份打开 PowerShell 执行一次
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

---

## 5. 第四步：安装 Python 依赖

```bat
:: 确认在虚拟环境内（有 (.venv) 前缀）
pip install --upgrade pip
pip install -r requirements.txt
```

**分步安装（便于排查网络问题）：**

```bat
pip install langgraph langchain langchain-openai openai networkx
pip install fastapi uvicorn websockets pydantic
```

> 国内网络加速（清华镜像）：
> ```bat
> pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
> ```

---

## 6. 第五步：安装 React 前端依赖

```bat
cd C:\wms_system\frontend_web
npm install
```

> 国内加速：
> ```bat
> npm install --registry=https://registry.npmmirror.com
> ```

---

## 7. 第六步：配置 DeepSeek API Key（可选）

### 方式一：当前会话临时生效

```bat
set DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
set DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
```

### 方式二：永久写入用户环境变量

```bat
setx DEEPSEEK_API_KEY "sk-xxxxxxxxxxxxxxxx"
setx DEEPSEEK_BASE_URL "https://api.deepseek.com/v1"
```

> 设置后**需重启命令行**才生效。
>
> **无 Key 也能跑**：Agent 内置规则引擎兜底，未配置时自动降级为纯规则推理，全系统功能不受影响。

---

## 8. 第八步：启动系统

### ① 运行测试（推荐先验证）

```bat
cd C:\wms_system
python run.py --test
```

预期输出：6 个模块 **188/188 测试全部通过**。

### ② 启动后端 API

```bat
python run.py --api
:: 或
uvicorn api.server:app --host 0.0.0.0 --port 8501 --reload
```

验证：浏览器打开 `http://localhost:8501/docs` 查看 Swagger 文档。

### ③ 启动前端（需已安装 Node.js）

```bat
:: 新开一个命令行窗口
cd C:\wms_system\frontend_web
npm run dev
```

浏览器打开 `http://localhost:8502`。

> Vite 已配置代理：`/api` → `http://localhost:8501`，`/ws` → WebSocket，前端请求无需改地址。

### ④ 一键全栈启动（API + 前端）

```bat
cd C:\wms_system
python run.py --all
```

---

## 9. API 端点清单

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 健康检查 |
| GET | `/api/tbox` | TBox 邻接表（本体结构） |
| GET | `/api/graph` | 全量图数据（节点+边） |
| GET | `/api/instances` | ABox 实例列表（`?type=Supplier` 过滤） |
| GET | `/api/instances/{type_key}` | 单实例查询（如 `Supplier:1024`） |
| POST | `/api/query` | Agent 多跳推理（返回 5 步追踪） |
| WS | `/ws` | WebSocket 实时推送 |

---

## 10. Win10 常见问题排查

| 现象 | 原因 | 解决 |
|------|------|------|
| `python` 不是内部或外部命令 | 安装时没勾选 PATH | 重装并勾选 `Add python.exe to PATH`，或用 `py` 命令 |
| `pip` 不是内部或外部命令 | PATH 未生效 | 用 `python -m pip install ...` |
| PowerShell 禁止运行脚本 | 执行策略限制 | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `ModuleNotFoundError: langgraph` | 依赖未装 | 确认虚拟环境已激活，重新 `pip install -r requirements.txt` |
| 端口被占用（8501/8502） | 其他程序占用 | `netstat -ano | findstr 8501` 查 PID → 任务管理器结束，或改 `--port` |
| `npm` 不是内部或外部命令 | Node.js 未装/未重启 | 安装 Node.js LTS 后重启命令行 |
| 推理无 LLM 润色 | 未配置 API Key | `setx DEEPSEEK_API_KEY ...` 后重启命令行 |
| 前端页面空白/请求失败 | 后端未启动 | 先启动 `python run.py --api`，再开前端 |
| 中文乱码 | 控制台编码 | 命令行执行 `chcp 65001` 切 UTF-8 |
| 防火墙弹窗 | 端口监听 | 本机使用选"允许访问"，局域网访问需放行 8501/8502 |

---

## 11. Win10 一键复现脚本（可选）

创建 `setup_win10.bat`（保存为 **ANSI/GBK 编码**，避免中文乱码）：

```bat
@echo off
chcp 65001 >nul
cd /d %~dp0

echo [1/5] 创建虚拟环境...
python -m venv .venv
call .venv\Scripts\activate.bat

echo [2/5] 升级 pip...
python -m pip install --upgrade pip

echo [3/5] 安装 Python 依赖...
pip install -r requirements.txt

echo [4/5] 安装前端依赖...
cd frontend_web
call npm install
cd ..

echo.
echo ==========================================
echo  环境搭建完成！
echo  测试:      python run.py --test
echo  启动 API:  python run.py --api
echo  启动前端:  cd frontend_web ^&^& npm run dev
echo ==========================================
pause
```

---

## 12. 目录对照（Win10）

```
C:\wms_system\
├── domain\         领域模型
├── pool\           实例池
├── graph\          知识图谱
├── agent\          推理引擎
├── api\            FastAPI 服务
├── frontend_web\   React 前端（npm run dev）
├── tests\          测试套件
├── docs\           文档
├── requirements.txt
└── run.py          起动脚本
```
