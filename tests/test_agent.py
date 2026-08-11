"""agent 模块 — ReAct 推理引擎功能测试

测试内容（ReAct 升级后）:
1. 无 Key 必须报错（删除规则降级）
2. WMSAgent 初始化 / ReActAgent 构造（注入测试替身 LLM）
3. 工具层：TBox 摘要（不完整加载）/ 模糊检索 / 精确取点 / 多边扩散
4. ReAct 循环：3 个代表性查询场景（供应商延迟影响生产 / 有哪些仓库 / 螺丝库存）
5. 扩散预算：步数耗尽时循环正确终止
6. 推理轨迹：reasoning_steps + trajectory 完整输出
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.graph import WMSAgent
from agent.react import ReActAgent, get_llm_client
from graph.tbox import TBoxLoader
from graph.graph_store import GraphStore
from graph.traversal import TraversalEngine
from graph.seed import generate_seed_data
from pool.instance_pool import InstancePool
from tests.fake_llm import ScriptedLLM

PASS = 0; FAIL = 0
def check(cond, msg):
    global PASS, FAIL
    if cond: PASS += 1; print(f"  ✅ {msg}")
    else: FAIL += 1; print(f"  ❌ {msg}")

print("=" * 60)
print("agent 模块测试（ReAct）")
print("=" * 60)


def build_agent(llm_steps=None, budget=None):
    """构造注入测试替身 LLM 的 ReAct Agent"""
    InstancePool.clear()
    tbox = TBoxLoader()
    store = GraphStore()
    data = generate_seed_data()
    all_entities = []
    for coll in data["entities"].values():
        all_entities.extend(coll)
    store.bulk_sync(all_entities, data["relations"])
    traversal = TraversalEngine(tbox, store)
    llm = ScriptedLLM(llm_steps or []) if llm_steps is not None else None
    kw = {"budget": budget} if budget else {}
    react = ReActAgent(tbox, traversal, llm=llm, **kw)
    return tbox, store, traversal, react


# ── 1. 无 Key 必须报错（不降级） ──
print("\n📦 1. 无 Key 必须报错（删除规则降级）")

# 临时重命名 .env 以模拟无 Key 环境
import builtins
_env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
_env_bak = _env_path + ".test_bak"
_env_exists = os.path.exists(_env_path)
if _env_exists:
    os.rename(_env_path, _env_bak)

_saved_env = os.environ.pop("DEEPSEEK_API_KEY", None)
try:
    get_llm_client()
    check(False, "无 Key 时 get_llm_client 应抛 RuntimeError")
except RuntimeError as e:
    check(True, f"无 Key 抛错: {str(e)[:40]}...")
except Exception as e:
    check(False, f"抛错类型错误: {type(e).__name__}")
finally:
    if _saved_env is not None:
        os.environ["DEEPSEEK_API_KEY"] = _saved_env
    if _env_exists:
        os.rename(_env_bak, _env_path)

# WMSAgent 无 Key 测试（使用独立临时环境）
InstancePool.clear()
tbox = TBoxLoader()
store = GraphStore()
data = generate_seed_data()
all_e = []
for coll in data["entities"].values():
    all_e.extend(coll)
store.bulk_sync(all_e, data["relations"])

if _env_exists:
    os.rename(_env_path, _env_bak)
_saved_env2 = os.environ.pop("DEEPSEEK_API_KEY", None)
agent_nokey = WMSAgent(tbox=tbox, graph_store=store, auto_seed=False)
check(agent_nokey.ready is False, "无 Key 时 WMSAgent.ready = False")
r = agent_nokey.query("有哪些仓库")
check(r["path_status"] == "config_error", "无 Key 查询返回 config_error")
check("DEEPSEEK_API_KEY" in r["final_answer"], "错误信息包含 Key 配置提示")
if _saved_env2 is not None:
    os.environ["DEEPSEEK_API_KEY"] = _saved_env2
if _env_exists:
    os.rename(_env_bak, _env_path)


# ── 2. 初始化 ──
print("\n📦 2. ReAct Agent 初始化（注入测试替身）")
tbox2, store2, traversal2, react2 = build_agent([("finish", {"answer": "ok", "confidence": 0.5})])
check(store2.node_count() > 20, f"节点数: {store2.node_count()}")
check(store2.edge_count() > 30, f"边数: {store2.edge_count()}")
check(react2.budget == 12, "默认步数预算 = 12")
check(traversal2.max_depth == 4, "默认扩散深度 = 4")
check(traversal2.max_expand == 5, "默认每轮扇出 = 5")
# 扩散预算参数可调
t3, s3, tr3, r3 = build_agent([("finish", {"answer": "x"})], budget=3)
check(r3.budget == 3, "预算参数可调整: budget=3")


# ── 3. 工具层测试 ──
print("\n📦 3. 工具层")

# TBox 摘要（不完整加载：无反向索引/完整邻接）
from agent.tools import ToolRegistry
tool = ToolRegistry(tbox2, traversal2)
summ = tool.list_types()
check("Warehouse(仓库、库房、仓储" in summ, "摘要含类型+中文别名")
check("get_neighbors" in summ, "摘要提示按需查询完整邻接")
check("←" not in summ and "反向" not in summ, "摘要不含完整反向邻接（不完整加载）")

# 模糊检索：中文别名
obs = tool.search_fuzzy(text="有哪些仓库")
check("Warehouse:1" in obs and "alias" in obs, f"别名'仓库'命中类型级: {obs[:60]}...")

# 模糊检索：实例 name 子串
obs2 = tool.search_fuzzy(text="螺丝")
check("Product:88" in obs2, f"子串'螺丝'命中 Product:88: {obs2[:80]}...")

# 精确取点
obs3 = tool.get_entity(key="Supplier:1024")
check("华东五金" in obs3, "get_entity 返回供应商属性")

# 多边扩散（Supplier → 3 条边）
obs4 = tool.expand(key="Supplier:1024", depth=1)
check("SUPPLIES" in obs4 and "HAS_PO" in obs4 and "FROM_SUPPLIER" in obs4,
      "扩散沿多条边同时展开: SUPPLIES/HAS_PO/FROM_SUPPLIER")

# 关系过滤扩散
obs5 = tool.expand(key="Product:88", rels=["STOCKS"], depth=1)
check("Inventory:" in obs5, f"按 STOCKS 关系过滤扩散: {obs5[:60]}...")


# ── 4. 用例1: 供应商延迟影响生产（多步多跳扩散） ──
print("\n📦 4. 用例1: '供应商 S-1024 的物料延迟会影响生产吗？'")
steps1 = [
    ("list_types", {}),
    ("get_entity", {"key": "Supplier:1024"}),
    ("expand", {"key": "Supplier:1024", "depth": 1}),
    ("expand", {"key": "InboundOrder:1", "depth": 1}),
    ("expand", {"key": "Product:88", "rels": ["BOM_PARENT"], "depth": 2}),
    ("finish", {"answer": "会。S-1024 供应 P-88 延迟 3 天，P-88 是生产计划 PP-001 所需物料，导致生产受影响。", "confidence": 0.85}),
]
t4, s4, tr4, react4 = build_agent(steps1)
res1 = react4.query("供应商 S-1024 的物料延迟会影响生产吗？")
check(res1["final_answer"].startswith("会"), f"最终答案: {res1['final_answer'][:30]}...")
check(res1["confidence"] == 0.85, "置信度透传")
check(len(res1["reasoning_steps"]) == 6, f"推理 6 步: {len(res1['reasoning_steps'])}")
check(any("expand" in st for st in res1["reasoning_steps"]), "推理轨迹含 expand 动作")
check("Supplier:1024" in res1["visited"], "visited 含 Supplier:1024")
check("InboundOrder:1" in res1["visited"], "visited 含 InboundOrder:1")
check("Product:88" in res1["visited"], "visited 含 Product:88")
check(len(res1["trajectory"]) >= 4, f"游走轨迹 ≥4 步: {len(res1['trajectory'])}")
steps_in_traj = [t["tool"] for t in res1["trajectory"]]
check("expand" in steps_in_traj, "轨迹记录 expand")


# ── 5. 用例2: 有哪些仓库（类型级枚举） ──
print("\n📦 5. 用例2: '有哪些仓库？'")
steps2 = [
    ("list_types", {}),
    ("search_fuzzy", {"text": "有哪些仓库"}),
    ("search", {"entity_type": "Warehouse", "field": "", "value": ""}),
    ("finish", {"answer": "系统中共有 1 个仓库：华东中心仓（WH-001，上海市浦东新区）。", "confidence": 0.9}),
]
t5, s5, tr5, react5 = build_agent(steps2)
res2 = react5.query("有哪些仓库？")
check("华东中心仓" in res2["final_answer"], f"答案: {res2['final_answer'][:40]}...")
check("Warehouse:1" in res2["visited"], "visited 含 Warehouse:1")
obs_fuzzy = res2["query_results"][1]["observation"]
check("Warehouse:1" in obs_fuzzy, "search_fuzzy 别名命中仓库")


# ── 6. 用例3: 螺丝库存（模糊锚点 + 扩散） ──
print("\n📦 6. 用例3: '螺丝还有多少库存？'")
steps3 = [
    ("list_types", {}),
    ("search_fuzzy", {"text": "螺丝"}),
    ("expand", {"key": "Product:88", "rels": ["STOCKS"], "depth": 1}),
    ("get_entity", {"key": "Inventory:1"}),
    ("finish", {"answer": "M8不锈钢螺丝（P-88）当前有库存记录，具体数量见库存台账。", "confidence": 0.8}),
]
t6, s6, tr6, react6 = build_agent(steps3)
res3 = react6.query("螺丝还有多少库存？")
check("P-88" in res3["final_answer"] or "螺丝" in res3["final_answer"], f"答案: {res3['final_answer'][:40]}...")
check("Product:88" in res3["visited"], "visited 含 Product:88（模糊锚点）")
check(any("Inventory" in t.get("summary", "") for t in res3["trajectory"]), "扩散轨迹含库存节点")


# ── 7. 扩散预算：步数耗尽 ──
print("\n📦 7. 预算耗尽处理")
steps7 = [("list_types", {}), ("search", {"entity_type": "Warehouse", "field": "", "value": ""})]
t7, s7, tr7, react7 = build_agent(steps7, budget=2)
res7 = react7.query("有多少仓库")
check(res7["confidence"] == 0.4, "预算耗尽置信度=0.4")
check("最大推理步数" in res7["final_answer"], "预算耗尽给出兜底说明")
check(len(res7["reasoning_steps"]) == 2, f"实际执行 2 步: {len(res7['reasoning_steps'])}")


# ── 8. prompt 内容断言（不完整加载 TBox + 导航地图） ──
print("\n📦 8. prompt 含 TBox 摘要（非完整邻接）+ 导航地图")
first_call = react5.llm.calls[0]
user_msg = first_call["messages"][1]["content"]
check("TBox 元数据摘要" in user_msg, "prompt 含 TBox 摘要标签")
check("Warehouse(仓库、库房、仓储" in user_msg, "prompt 摘要含中文别名")
check("TBox 导航地图" in user_msg, "prompt 含 TBox 导航地图")
check(len(user_msg) > 500, f"用户 prompt 含导航规划（{len(user_msg)} 字符）")


# ── 9. 并行 Function Calling ──
print("\n📦 9. 并行 Function Calling（单步多工具）")
parallel_steps = [
    ("list_types", {}),
    [("get_entity", {"key": "Supplier:1024"}),
     ("expand", {"key": "Supplier:1024", "depth": 1}),
     ("search_fuzzy", {"text": "螺丝"})],
    ("finish", {"answer": "并行检索完成", "confidence": 0.85}),
]
t9, s9, tr9, react9 = build_agent(parallel_steps)
res9 = react9.query("供应商供应哪些螺丝并扩散")
check(len(res9["reasoning_steps"]) == 5, f"并行查询：5 行输出（list_types 1 + 并行3 + finish 1）= {len(res9['reasoning_steps'])}")
check(res9["confidence"] == 0.85, "置信度透传")
step2_actions = [t["tool"] for t in res9["query_results"] if t.get("tool") in ("get_entity", "expand", "search_fuzzy")]
check(len(step2_actions) == 3, f"第 2 步并行执行 3 个工具: {step2_actions}")


# ── 10. TBox 预规划 + 证据审计 ──
print("\n📦 10. TBox 预规划 + 证据审计")
from agent.planner import TBoxPlanner
from agent.auditor import EvidenceAuditor
planner = TBoxPlanner(tbox2)
plan = planner.plan("供应商 S-1024 的物料延迟会影响生产吗？")
check(len(plan["anchors"]) >= 1, f"锚点类型: {plan['anchors']}")
check(len(plan["goals"]) >= 1, f"目标类型: {plan['goals']}")
check(len(plan["paths"]) >= 1, f"候选路径 ≥1: {len(plan['paths'])}")
check("TBox 导航地图" in plan["map_text"], "导航地图文本格式正确")
check("关键关系" in plan["map_text"], "地图含关键关系提示")

auditor = EvidenceAuditor(tbox2, traversal2)
audit = auditor.audit(plan)
check("completeness" in audit, "审计结果含完整性分数")
check("audit_text" in audit, "审计结果含文本报告")

# 验证 plan 含仓库场景
plan2 = planner.plan("有哪些仓库")
check("Warehouse" in plan2["anchors"] or "Warehouse" in str(plan2["goals"]),
      f"仓库查询识别: anchors={plan2['anchors']} goals={plan2['goals']}")


# ── 11. Write 工具测试 ──
print("\n📦 11. Write 工具（create_entity / update_entity / execute_action）")
from agent.tools import ToolRegistry
tool_w = ToolRegistry(tbox2, traversal2)

# 创建实体
obs_create = tool_w.create_entity(entity_type="InboundOrder", properties={
    "inbound_id": 99, "inbound_no": "IB-20260807-TEST",
    "warehouse_id": 1, "supplier_id": 1024, "status": "pending"
})
check("✅ 已创建 InboundOrder:99" in obs_create, f"创建实体: {obs_create[:50]}...")

# 更新实体
obs_update = tool_w.update_entity(key="InboundOrder:99", properties={"delay_days": 2, "status": "DELAYED"})
check("✅ 已更新" in obs_update, f"更新实体: {obs_update[:50]}...")

# 执行安全操作（查询状态）
obs_status = tool_w.execute_action(key="InboundOrder:99", action="get_status")
check("DELAYED" in obs_status, f"状态查询: {obs_status[:50]}...")

# 执行危险操作（需要确认）
obs_danger = tool_w.execute_action(key="InboundOrder:99", action="cancel", confirm=False)
check("二次确认" in obs_danger or "⚠️" in obs_danger, f"危险操作需确认: {obs_danger[:60]}...")

# 确认后执行危险操作
obs_exec = tool_w.execute_action(key="InboundOrder:99", action="cancel", confirm=True)
check("已取消" in obs_exec or "取消" in obs_exec, f"确认后取消: {obs_exec[:50]}...")

# 库存操作
obs_reserve = tool_w.execute_action(key="Inventory:1", action="reserve", params={"qty": 50}, confirm=False)
check("已预留" in obs_reserve or "预留" in obs_reserve, f"库存预留: {obs_reserve[:50]}...")

# 提议操作
obs_propose = tool_w.propose_action(key="InboundOrder:1", action="cancel")
check("操作提议" in obs_propose, f"操作提议: {obs_propose[:50]}...")


# ── 汇总 ──
print("\n" + "=" * 60)
print(f"测试结果: {PASS}/{PASS + FAIL} 通过, {FAIL} 失败")
print("=" * 60)
sys.exit(1 if FAIL else 0)
