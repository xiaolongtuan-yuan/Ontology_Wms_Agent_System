# WMS 语义化智能仓储 Agent — 运行环境搭建指南

> 版本：v1.0 ｜ 适用系统：Linux / macOS / Windows（WSL）
> 项目根目录：`wms_system/`

---

## 1. 环境总览

| 组件 | 技术选型 | 版本要求 |
|------|----------|----------|
| 语言 | Python | ≥ 3.10（开发环境 3.12.3） |
| 领域模型 | dataclass + 枚举 | 标准库 |
| 知识图谱 | NetworkX | ≥ 3.6 |
| Agent 引擎 | LangGraph | ≥ 1.2 |
| LLM 推理 | DeepSeek API（OpenAI 兼容） | openai SDK ≥ 2.5 |
| API 服务 | FastAPI + Uvicorn | ≥ 0.14 / ≥ 0.52 |
| WebSocket | websockets | ≥ 15 |
| 前端 | Streamlit + Cytoscape.js | ≥ 1.45 / ≥ 0.2.1（最新 0.2.1，无更高版本） |

> 说明：本系统不依赖 Docker / Neo4j / 外部数据库，全部数据内存化，单机即可完整运行。

---

## 2. 搭建步骤

### Step 1 — 安装 Python 3.10+

```bash
python3 --version   # 确认 ≥ 3.10
```

如未安装：
```bash
# Ubuntu / Debian
sudo apt update && sudo apt install -y python3 python3-pip python3-venv

# macOS (Homebrew)
brew install python@3.12
```

### Step 2 — 创建虚拟环境（推荐）

```bash
cd wms_system

# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate

# Windows (PowerShell)
# python -m venv .venv
# .venv\Scripts\activate
```

### Step 3 — 安装依赖

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

**分步安装（便于排查网络问题）：**

```bash
# ① 核心 + 图谱 + API
pip install langgraph langchain langchain-openai openai networkx
pip install fastapi uvicorn websockets pydantic

# ② 前端（可选，仅运行 Web UI 时需要）
pip install streamlit streamlit-cytoscape
```

> 国内网络加速：`pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt`

### Step 4 — 配置 DeepSeek API Key

方式一：环境变量（推荐）

```bash
export DEEPSEEK_API_KEY="sk-xxxxxxxxxxxxxxxx"
export DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"
```

方式二：写入 `~/.bashrc` 持久化

```bash
echo 'export DEEPSEEK_API_KEY="sk-xxxxxxxxxxxxxxxx"' >> ~/.bashrc
echo 'export DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"' >> ~/.bashrc
source ~/.bashrc
```

方式三：Windows PowerShell

```powershell
$env:DEEPSEEK_API_KEY = "sk-xxxxxxxxxxxxxxxx"
$env:DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
```

> **无 Key 也能跑**：Agent 内置规则引擎兜底，未配置 Key 时自动降级为纯规则推理，全系统功能不受影响，仅多跳推理的"结果综合"环节没有 LLM 润色。

### Step 5 — 验证安装

```bash
python3 -c "import langgraph, networkx, fastapi; print('核心依赖 OK')"
python3 -c "import streamlit; print('streamlit', streamlit.__version__)"   # 前端可选
```

---

## 3. 启动系统

### 方式一：一键测试（推荐先跑这个）

```bash
python3 run.py --test
```

预期输出：6 个模块 174/175 条测试通过（前端模块中 Streamlit 安装检查除外）。

### 方式二：启动 API 服务

```bash
python3 run.py --api
# 或
uvicorn api.server:app --host 0.0.0.0 --port 8501 --reload
```

验证：浏览器打开 `http://localhost:8501/docs` 查看 Swagger 接口文档。

### 方式三：启动前端

```bash
python3 run.py --frontend
# 或
streamlit run frontend/app.py --server.port=8502
```

浏览器打开 `http://localhost:8502`。

### 方式四：同时启动

```bash
python3 run.py --all
# API → http://localhost:8501
# 前端 → http://localhost:8502
```

---

## 4. API 端点清单

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 健康检查 |
| GET | `/tbox` | TBox 邻接表（本体结构） |
| GET | `/graph` | 全量图数据（节点+边，供前端可视化） |
| GET | `/instances` | ABox 实例列表（支持 `?type=Supplier` 过滤） |
| GET | `/instances/{type_key}` | 单实例查询（如 `Supplier:1024`） |
| POST | `/query` | Agent 多跳推理查询（返回 5 步推理追踪） |
| WS | `/ws` | WebSocket 实时推送 |

---

## 5. 常见问题排查

| 现象 | 原因 | 解决 |
|------|------|------|
| `ModuleNotFoundError: langgraph` | 依赖未装 | `pip install -r requirements.txt` |
| Streamlit 测试失败 | 前端依赖缺失 | `pip install streamlit streamlit-cytoscape` |
| 推理无 LLM 润色 | 未配置 API Key | 配置 `DEEPSEEK_API_KEY`；或确认可接受规则引擎降级 |
| 端口被占用 | 8501/8502 冲突 | `lsof -i:8501` 查占用，改 `--port` |
| 导入 models 报 dataclass 顺序错误 | 版本兼容问题 | 确认 `StatusLog.entity_id` 带默认值 `int = 0`（已在代码中修复） |
| 网络慢/超时 | 依赖源慢 | 使用清华镜像 `-i https://pypi.tuna.tsinghua.edu.cn/simple` |

---

## 6. 一键复现脚本（可选）

创建 `setup.sh` 并执行：

```bash
#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

python3 -m venv .venv || true
source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

echo ""
echo "✅ 环境搭建完成！"
echo "  启动测试:   python run.py --test"
echo "  启动 API:   python run.py --api"
echo "  启动前端:   python run.py --frontend"
echo ""
echo "  提示: 配置 DEEPSEEK_API_KEY 后可启用 LLM 推理润色"
```

```bash
chmod +x setup.sh && ./setup.sh
```

---

## 7. 当前环境状态（2026-08-06）

| 依赖 | 状态 |
|------|------|
| langgraph / langchain / langchain-openai / openai | ✅ 已安装 |
| networkx | ✅ 已安装 |
| fastapi / uvicorn / websockets / pydantic | ✅ 已安装 |
| streamlit / streamlit-cytoscape | ⏳ 后台安装中（网络较慢，安装完成即可启动前端） |

> 后端全部组件当前已就绪，`python3 run.py --test` 与 `python3 run.py --api` 立即可用。
