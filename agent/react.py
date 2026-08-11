# agent/react.py
"""ReAct Agent — Thought → Action → Observation 循环

架构升级（对应 ReAct 改造需求）：
- 以 TBox 元数据为「地图」，通过 list_types 读取紧凑摘要（不完整加载 TBox 进提示词），
  需要时用 get_neighbors(type) 按需查询完整邻接
- 通过 get_entity / search / search_fuzzy / expand 自由检索 ABox 图谱，
  可多起点、多边同时扩散游走（非单链），最终返回带轨迹的推理图
- 必须使用 LLM 推理：无 DEEPSEEK_API_KEY 直接报错，不再做规则引擎降级
"""
from __future__ import annotations
import json
import os
from typing import Any, Callable, Dict, Generator, List, Optional

from graph.tbox import TBoxLoader
from graph.traversal import TraversalEngine
from agent.tools import ToolRegistry
from agent.planner import TBoxPlanner

LLM_MODEL = "deepseek-v4-flash"

# ── 扩散预算参数（可调整，先保留默认值） ──
DEFAULT_BUDGET = 12     # 最大 ReAct 循环步数（含 finish）
DEFAULT_MAX_DEPTH = 4   # 扩散深度上限：游走最多向外扩几层
DEFAULT_MAX_EXPAND = 5  # 每轮扇出上限：单节点最多扩展几个邻居


def get_llm_client():
    """
    构造 DeepSeek LLM 客户端。
    【约束】ReAct Agent 必须使用 LLM 推理：缺少 Key 时抛出明确错误，不做降级。
    """
    # 加载项目根目录 .env（若存在），再回退到系统环境变量
    try:
        from dotenv import load_dotenv
        _env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        load_dotenv(_env_path, override=False)
    except ImportError:
        pass

    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
    if not key:
        raise RuntimeError(
            "缺少 DEEPSEEK_API_KEY：ReAct Agent 必须使用 LLM 推理。\n"
            "请设置环境变量后重试，例如：\n"
            "  export DEEPSEEK_API_KEY=sk-xxxx\n"
            "  export DEEPSEEK_BASE_URL=https://api.deepseek.com/v1"
        )
    from openai import OpenAI
    return OpenAI(api_key=key, base_url=base)


SYSTEM_PROMPT = """你是仓储物流领域的知识图谱推理 Agent（ReAct 模式）。

【能力】
- TBox 本体（领域元数据）：实体类型 + 关系 + 中文别名。用 list_types 读取摘要，get_neighbors 按需查询某类型的完整关系。
- ABox 实例图谱（运行时真实数据）：仓库/库区/库位/货品/供应商/客户/承运商/各类单据/库存/生产计划/物流单等。
  用 get_entity / search / search_fuzzy / expand 自由检索与游走。

【工作循环】Thought → Action → Observation：
1. Thought：根据目标判断还缺什么证据，选择下一步行动（先想清楚再动）。
2. Action：调用工具。可从多个锚点同时并行扩散（如同时 expand 多个起点），一次返回多个 tool_call。
3. Observation：观察返回结果，更新已有证据。
4. 证据充分后调用 finish(answer, confidence) 结束并给出最终答案。

【游走策略】
- 起点可能有多个：先用 search_fuzzy / search 找到所有相关锚点，从每个锚点向外扩散。
- 同时扩散：在一步中可对多个锚点同时调用 expand，沿多条边并行游走（如 STOCKS/STORED_AT/SUPPLIES/HANDLES/CONTAINS/REFERENCES_SO 等），
  不要只走一条单链；关系即证据，影响链由节点间关系推导。
- search_fuzzy 支持中文别名（'仓库'→Warehouse、'运单'→Shipment、'螺丝'→Product）和模糊子串。
- 最终答案用中文，并简述推理依据（路径/关系）。"""


class ReActAgent:
    """ReAct 循环 Agent：基于 TBox 元数据自由检索 ABox 图谱"""

    def __init__(self, tbox: TBoxLoader, traversal: TraversalEngine,
                 llm: Optional[Any] = None,
                 budget: int = DEFAULT_BUDGET,
                 max_depth: int = DEFAULT_MAX_DEPTH,
                 max_expand: int = DEFAULT_MAX_EXPAND):
        self.tbox = tbox
        self.traversal = traversal
        self.tools = ToolRegistry(tbox, traversal)
        self.planner = TBoxPlanner(tbox)
        # 显式注入 llm（测试用）或从环境构造；无 Key 时 get_llm_client 抛错 → 不降级
        self.llm = llm if llm is not None else get_llm_client()

        # ── 扩散预算参数（可调整：步数 / 深度 / 扇出） ──
        self.budget = int(budget)             # 最大 ReAct 循环步数
        self.traversal.max_depth = int(max_depth)     # 扩散深度上限
        self.traversal.max_expand = int(max_expand)   # 每轮扇出上限
        self._current_plan = None

    # ==================== 主循环 ====================

    def query(self, user_query: str) -> Dict[str, Any]:
        """执行一次 ReAct 推理（非流式），返回兼容结果 + 轨迹推理图"""
        result = None
        for event in self.query_stream(user_query):
            if event["type"] == "done":
                result = event["data"]
        return result or self._empty_result("no_stream_data")

    def query_stream(self, user_query: str, history: List[Dict[str, Any]] = None
                     ) -> Generator[Dict[str, Any], None, None]:
        """流式 ReAct 推理，每步 yield 事件供 WebSocket 实时推送"""
        if self.llm is None:
            yield {"type": "error", "data": "ReAct Agent 未配置 LLM 客户端，无法推理。"}
            return

        self.traversal.reset_trajectory()
        tbox_summary = self.tbox.meta_summary(with_relations=True, max_out=5)
        plan = self.planner.plan(user_query)
        self._current_plan = plan

        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
        ]
        if history:
            messages.extend(history)
        messages.append({
            "role": "user",
            "content": f"用户问题：{user_query}\n\n"
                       f"【TBox 元数据摘要】（完整邻接请用 get_neighbors 查询）\n{tbox_summary}\n\n"
                       f"{plan['map_text']}",
        })

        thoughts: List[Dict[str, Any]] = []
        evidence: List[str] = []
        final_answer = ""
        confidence = 0.0
        finished = False

        yield {"type": "start", "data": {"query": user_query, "plan": plan}}

        for step in range(1, self.budget + 1):
            if step == 4:
                from agent.auditor import EvidenceAuditor
                auditor = EvidenceAuditor(self.tbox, self.traversal)
                audit_result = auditor.audit(plan)
                if audit_result["should_stop"]:
                    messages.append({
                        "role": "system",
                        "content": audit_result["audit_text"]
                            + "\n\n证据已充分，请调用 finish 给出最终答案。"
                    })
                    confidence = audit_result["completeness"]

            if step == self.budget - 1:
                messages.append({
                    "role": "system",
                    "content": "⚠️ 仅剩 1 步推理预算。请综合已有证据调用 finish 给出答案，不要继续检索。"
                })

            # ── Thought ──
            resp = self.llm.chat.completions.create(
                model=LLM_MODEL,
                messages=messages,
                tools=self.tools.schemas(),
                tool_choice="auto",
            )
            msg = resp.choices[0].message
            thought = (msg.content or "").strip()

            # ── 推送 thought 事件 ──
            yield {"type": "thought", "data": {"step": step, "thought": thought}}

            if not getattr(msg, "tool_calls", None):
                final_answer = msg.content or "（未给出回答）"
                confidence = 0.7
                thoughts.append({"step": step, "thought": thought,
                                 "action": "finish(text)", "args": {}, "observation": final_answer})
                finished = True
                yield {"type": "action", "data": {"step": step, "action": "finish(text)", "observation": final_answer}}
                break

            # ── 并行执行 tool_calls ──
            finish_found = False
            step_actions = []
            for tc in msg.tool_calls:
                name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}

                if name == "finish":
                    final_answer = str(args.get("answer", ""))
                    confidence = float(args.get("confidence", 0.8))
                    step_actions.append({"tool_call_id": tc.id, "name": "finish",
                                         "args": args, "observation": final_answer})
                    finish_found = True
                    break

                if name == "audit":
                    args["plan"] = self._current_plan

                obs = self.tools.execute(name, **args)
                evidence.append(obs)
                step_actions.append({"tool_call_id": tc.id, "name": name,
                                     "args": args, "observation": obs})

            for sa in step_actions:
                thoughts.append({"step": step, "thought": thought,
                                 "action": sa["name"], "args": sa["args"],
                                 "observation": sa["observation"]})
                # ── 推送 action + observation 事件 ──
                yield {"type": "action", "data": {
                    "step": step, "action": sa["name"],
                    "args": sa["args"], "observation": str(sa["observation"])[:500]
                }}

            messages.append({"role": "assistant", "content": thought,
                             "tool_calls": list(msg.tool_calls)})
            for sa in step_actions:
                messages.append({"role": "tool",
                                 "tool_call_id": sa["tool_call_id"],
                                 "content": sa["observation"]})

            if finish_found:
                finished = True
                break

        if not finished:
            final_answer = ("已达到最大推理步数(%d)。已收集证据如下，可基于这些证据继续分析：\n%s"
                            % (self.budget, "\n".join(evidence[-6:])))
            confidence = 0.4

        result = self._compose_result(user_query, thoughts, final_answer, confidence)
        # 序列化 messages — 将 OpenAI 对象转为纯 dict，避免 JSON 序列化失败
        result["messages"] = _serialize_messages(messages)
        yield {"type": "done", "data": result}

    # ==================== 结果组装 ====================

    def _compose_result(self, user_query: str, thoughts: List[Dict[str, Any]],
                        final_answer: str, confidence: float) -> Dict[str, Any]:
        """组装兼容查询结果 + 轨迹推理图"""
        reasoning_steps = []
        seen_steps = set()
        for t in thoughts:
            step_tag = t['step']
            if step_tag not in seen_steps:
                line = f"#{step_tag} [Thought] {t.get('thought') or '—'}"
                seen_steps.add(step_tag)
            else:
                line = f"#{step_tag} [Thought] （同上）"
            if t["action"] != "finish(text)":
                line += f"\n    [Action] {t['action']}({json.dumps(t['args'], ensure_ascii=False)})"
            line += f"\n    [Observation] {str(t['observation'])[:300]}"
            reasoning_steps.append(line)

        return {
            "intent": "react",
            "goal_keywords": [],
            "anchor_entity_type": "",
            "anchor_entity_key": "",
            "path_description": "",
            "path_status": "react_loop",
            "final_answer": final_answer,
            "recommendations": [],
            "confidence": confidence,
            "reasoning_steps": reasoning_steps,
            "query_results": [{"tool": t["action"], "args": t["args"],
                               "observation": t["observation"]} for t in thoughts],
            "trajectory": self.traversal.trajectory,  # 推理图轨迹（时序节点/边）
            "visited": sorted(self.traversal.visited),
            "plan": self._current_plan,
        }

    def _empty_result(self, status: str) -> Dict[str, Any]:
        return {
            "intent": "error", "goal_keywords": [], "anchor_entity_type": "",
            "anchor_entity_key": "", "path_description": "", "path_status": status,
            "final_answer": "", "recommendations": [], "confidence": 0.0,
            "reasoning_steps": [], "query_results": [], "trajectory": [], "visited": [],
        }


def _serialize_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """将 OpenAI 对象或 dict 转为纯 dict（兼容多轮历史反序列化）"""
    result = []
    for m in messages:
        d = {"role": m.get("role", ""), "content": m.get("content", "") or ""}
        tcs = m.get("tool_calls")
        if tcs:
            d["tool_calls"] = []
            for tc in tcs:
                # 兼容两种格式: OpenAI 对象 (tc.function.name) / 反序列化 dict (tc["function"]["name"])
                fn = tc.get("function") if isinstance(tc, dict) else getattr(tc, "function", None)
                d["tool_calls"].append({
                    "id": tc.get("id", "") if isinstance(tc, dict) else getattr(tc, "id", ""),
                    "type": "function",
                    "function": {
                        "name": fn.get("name", "") if isinstance(fn, dict) else getattr(fn, "name", ""),
                        "arguments": fn.get("arguments", "") if isinstance(fn, dict) else getattr(fn, "arguments", ""),
                    }
                })
        if m.get("tool_call_id"):
            d["tool_call_id"] = m["tool_call_id"]
            d["role"] = "tool"
        result.append(d)
    return result
