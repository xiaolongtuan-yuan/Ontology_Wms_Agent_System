# agent/state.py
"""LangGraph Agent 状态定义"""
from typing import TypedDict, List, Dict, Any, Annotated
import operator


class AgentState(TypedDict):
    """Agent 状态 — 在 LangGraph 节点间传递"""
    
    # 输入
    user_query: str
    
    # 意图识别
    intent: str                          # 自然语言意图描述
    goal_keywords: List[str]             # BFS 目标关键词，如 ["ProductionPlan"]
    
    # 实体抽取
    anchor_entity_type: str              # 锚点实体类型，如 "Supplier"
    anchor_entity_key: str               # 锚点实例键，如 "Supplier:1024"
    extracted_entities: List[Dict[str, str]]  # [{type, key, raw}]
    
    # 路径规划 (TBox)
    planned_path: List[dict]             # TBox BFS 输出的路径步骤
    path_description: str                # 人类可读路径描述
    
    # 查询执行 (ABox)
    query_results: List[Dict[str, Any]]  # 每跳的查询结果
    path_status: str                     # "complete" | "partial" | "broken"
    
    # 结果综合
    reasoning_steps: Annotated[List[str], operator.add]  # 推理步骤日志
    final_answer: str                    # 最终答案
    recommendations: List[str]           # 建议列表
    confidence: float                    # 置信度 0-1
