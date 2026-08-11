"""api 层 — ReAct 查询 3 用例 API 测试

通过 FastAPI TestClient 走完整 HTTP 链路（/api/query），注入测试替身 LLM，
验证 ReAct 循环 + 模糊检索 + 多边扩散 + 轨迹推理图在 API 层的完整输出。
"""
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
print("api 层 ReAct 查询测试（3 用例）")
print("=" * 60)

client = TestClient(app)

# ── 用例 1: 供应商延迟影响生产（多起点/多边扩散） ──
print("\n📦 用例1: '供应商 S-1024 的物料延迟会影响生产吗？'")
steps1 = [
    ("list_types", {}),
    ("get_entity", {"key": "Supplier:1024"}),
    ("expand", {"key": "Supplier:1024", "depth": 1}),
    ("expand", {"key": "InboundOrder:1", "depth": 1}),
    ("expand", {"key": "Product:88", "rels": ["BOM_PARENT"], "depth": 2}),
    ("finish", {"answer": "会。S-1024 供应 P-88 延迟 3 天，P-88 是生产计划 PP-001 所需物料，导致生产受影响。", "confidence": 0.85}),
]
server_mod._agent = WMSAgent(llm=ScriptedLLM(steps1), auto_seed=True)
r1 = client.post("/api/query", json={"query": "供应商 S-1024 的物料延迟会影响生产吗？"}).json()

check(r1["path_status"] == "react_loop", f"path_status=react_loop: {r1['path_status']}")
check(r1["final_answer"].startswith("会"), f"答案: {r1['final_answer'][:30]}...")
check(r1["confidence"] == 0.85, "置信度=0.85")
check(len(r1["reasoning_steps"]) == 6, f"推理 6 步: {len(r1['reasoning_steps'])}")
check(len(r1["trajectory"]) >= 4, f"轨迹 ≥4 步: {len(r1['trajectory'])}")
check("Supplier:1024" in r1["visited"] and "InboundOrder:1" in r1["visited"]
      and "Product:88" in r1["visited"], "visited 含关键游走节点")
traj_tools = [t["tool"] for t in r1["trajectory"]]
check(traj_tools.count("expand") >= 3, f"轨迹含 3 次以上 expand: {traj_tools}")
check(any("SUPPLIES" in str(t.get("summary", "")) for t in r1["trajectory"]), "轨迹含 SUPPLIES 关系")
print(f"  └─ 答案: {r1['final_answer'][:60]}...")

# ── 用例 2: 有哪些仓库（中文别名 → 类型级枚举） ──
print("\n📦 用例2: '有哪些仓库？'")
steps2 = [
    ("list_types", {}),
    ("search_fuzzy", {"text": "有哪些仓库"}),
    ("search", {"entity_type": "Warehouse", "field": "", "value": ""}),
    ("finish", {"answer": "系统中共有 1 个仓库：华东中心仓（WH-001，上海市浦东新区）。", "confidence": 0.9}),
]
server_mod._agent = WMSAgent(llm=ScriptedLLM(steps2), auto_seed=True)
r2 = client.post("/api/query", json={"query": "有哪些仓库？"}).json()

check("华东中心仓" in r2["final_answer"], f"答案: {r2['final_answer'][:40]}...")
check("Warehouse:1" in r2["visited"], "别名'仓库'→Warehouse:1 进入推理图")
fuzzy_obs = r2["query_results"][1]["observation"]
check("alias" in fuzzy_obs, f"search_fuzzy 类型级命中: {fuzzy_obs[:50]}...")
check(r2["trajectory"][0]["tool"] == "search_fuzzy", "轨迹第一步为 search_fuzzy")
print(f"  └─ 答案: {r2['final_answer'][:60]}...")

# ── 用例 3: 螺丝库存（模糊锚点 + 关系过滤扩散） ──
print("\n📦 用例3: '螺丝还有多少库存？'")
steps3 = [
    ("list_types", {}),
    ("search_fuzzy", {"text": "螺丝"}),
    ("expand", {"key": "Product:88", "rels": ["STOCKS"], "depth": 1}),
    ("get_entity", {"key": "Inventory:1"}),
    ("finish", {"answer": "M8不锈钢螺丝（P-88）当前库存记录 Inventory:1，可用量 550。", "confidence": 0.8}),
]
server_mod._agent = WMSAgent(llm=ScriptedLLM(steps3), auto_seed=True)
r3 = client.post("/api/query", json={"query": "螺丝还有多少库存？"}).json()

check("550" in r3["final_answer"] or "Inventory:1" in r3["final_answer"], f"答案: {r3['final_answer'][:50]}...")
check("Product:88" in r3["visited"], "模糊锚点 Product:88 进入推理图")
check(any("STOCKS" in str(t.get("summary", "")) for t in r3["trajectory"]), "轨迹含 STOCKS 扩散")
print(f"  └─ 答案: {r3['final_answer'][:60]}...")

# ── 附加: 无 Key 时 /api/query 返回配置错误 ──
print("\n📦 附加: 无 Key 时 API 查询返回明确错误")
_env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
_env_bak = _env_path + ".api_test_bak"
_env_exists = os.path.exists(_env_path)
if _env_exists:
    os.rename(_env_path, _env_bak)
_saved_key = os.environ.pop("DEEPSEEK_API_KEY", None)

server_mod._agent = WMSAgent(llm=None, auto_seed=True)   # 无 Key → react=None
r_err = client.post("/api/query", json={"query": "有哪些仓库"}).json()
check(r_err["path_status"] == "config_error", "无 Key 返回 config_error")
check("DEEPSEEK_API_KEY" in r_err["final_answer"], "错误信息含 Key 配置指引")
check(r_err["confidence"] == 0.0, "无 Key 置信度=0")

if _saved_key is not None:
    os.environ["DEEPSEEK_API_KEY"] = _saved_key
if _env_exists:
    os.rename(_env_bak, _env_path)

# ── 附加: /api/tbox 暴露中文别名 ──
print("\n📦 附加: /api/tbox 元数据接口")
tb = client.get("/api/tbox").json()
check("entity_types" in tb and len(tb["entity_types"]) > 0, f"类型数: {len(tb['entity_types'])}")
check("Warehouse" in tb["entity_types"], "TBox 含 Warehouse 类型")

# ── 汇总 ──
print("\n" + "=" * 60)
print(f"测试结果: {PASS}/{PASS + FAIL} 通过, {FAIL} 失败")
print("=" * 60)
sys.exit(1 if FAIL else 0)
