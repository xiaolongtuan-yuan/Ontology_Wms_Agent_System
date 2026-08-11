"""api 模块 — FastAPI 服务层功能测试"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from api.server import app
from api import server as server_mod
from agent.graph import WMSAgent
from tests.fake_llm import ScriptedLLM

PASS = 0; FAIL = 0
def check(cond, msg):
    global PASS, FAIL
    if cond: PASS += 1; print(f"  ✅ {msg}")
    else: FAIL += 1; print(f"  ❌ {msg}")

print("=" * 60)
print("api 模块测试")
print("=" * 60)

client = TestClient(app)

# ── 1. 健康检查 ──
print("\n📦 1. 健康检查")
resp = client.get("/health")
check(resp.status_code == 200, f"状态码: {resp.status_code}")
check(resp.json()["status"] == "ok", "服务正常")

# ── 2. TBox 数据 ──
print("\n📦 2. TBox 数据")
resp = client.get("/api/tbox")
check(resp.status_code == 200, f"状态码: {resp.status_code}")
data = resp.json()
check("adjacency" in data, "返回邻接表")
check(len(data["entity_types"]) > 20, f"实体类型数: {len(data['entity_types'])}")

# ── 3. 图数据 ──
print("\n📦 3. 图数据")
resp = client.get("/api/graph")
check(resp.status_code == 200, f"状态码: {resp.status_code}")
data = resp.json()
check(data["node_count"] > 20, f"节点数: {data['node_count']}")
check(data["edge_count"] > 30, f"边数: {data['edge_count']}")
check(len(data["nodes"]) == data["node_count"], "节点列表长度一致")
check(len(data["edges"]) == data["edge_count"], "边列表长度一致")

# ── 4. 实例列表 ──
print("\n📦 4. 实例列表")
resp = client.get("/api/instances")
check(resp.status_code == 200, f"状态码: {resp.status_code}")
data = resp.json()
check(len(data) > 20, f"实例数: {len(data)}")

# 按类型过滤
resp = client.get("/api/instances?entity_type=Supplier")
check(resp.status_code == 200, f"过滤状态码: {resp.status_code}")
data = resp.json()
check(len(data) >= 3, f"Supplier 数量: {len(data)}")

# ── 5. 单实例查询 ──
print("\n📦 5. 单实例查询")
resp = client.get("/api/instance/Supplier:1024")
check(resp.status_code == 200, f"Supplier:1024 状态码: {resp.status_code}")
data = resp.json()
check(data["properties"]["supplier_code"] == "S-1024", "supplier_code 正确")

resp = client.get("/api/instance/Product:88")
check(resp.status_code == 200, f"Product:88 状态码: {resp.status_code}")

resp = client.get("/api/instance/NotExist:999")
check(resp.status_code == 404, f"不存在的实例: {resp.status_code}")

# ── 6. Agent 查询 ──
print("\n📦 6. Agent 查询")
# 注入测试替身 LLM（ReAct 循环，验证完整链路输出）
_steps = [
    ("list_types", {}),
    ("get_entity", {"key": "Supplier:1024"}),
    ("expand", {"key": "Supplier:1024", "depth": 1}),
    ("expand", {"key": "InboundOrder:1", "depth": 1}),
    ("expand", {"key": "Product:88", "rels": ["BOM_PARENT"], "depth": 2}),
    ("finish", {"answer": "会。S-1024 供应 P-88 延迟 3 天，P-88 是生产计划 PP-001 所需物料，导致生产受影响。", "confidence": 0.85}),
]
server_mod._agent = WMSAgent(llm=ScriptedLLM(_steps), auto_seed=True)
resp = client.post("/api/query", json={"query": "供应商 S-1024 延迟了会影响生产吗？"})
check(resp.status_code == 200, f"状态码: {resp.status_code}")
data = resp.json()
check(data["path_status"] == "react_loop", "统一 ReAct 循环")
check(data["final_answer"] != "", "有答案")
check(len(data["reasoning_steps"]) >= 3, f"推理步骤 {len(data['reasoning_steps'])} 步")
check(data["confidence"] > 0, f"置信度: {data['confidence']}")
check(len(data["trajectory"]) >= 3, f"推理图轨迹 {len(data['trajectory'])} 步")
check(len(data["visited"]) > 0, f"游走节点 {len(data['visited'])} 个")

print(f"\n  ┌─ 状态: {data['path_status']}")
print(f"  ├─ 答案: {data['final_answer'][:100]}...")
print(f"  ├─ 步骤数: {len(data['reasoning_steps'])}")
print(f"  ├─ 轨迹: {len(data['trajectory'])} 步, 节点 {len(data['visited'])} 个")
print(f"  └─ 置信度: {data['confidence']}")

# ── 汇总 ──
total = PASS + FAIL
print(f"\n{'=' * 60}")
print(f"测试结果: {PASS}/{total} 通过, {FAIL} 失败")
if FAIL == 0:
    print("🎉 api 模块全部通过！")
else:
    print(f"⚠️  {FAIL} 项失败！")
print(f"{'=' * 60}")
