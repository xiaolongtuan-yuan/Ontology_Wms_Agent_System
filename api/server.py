# api/server.py
"""FastAPI 服务层 — REST API + WebSocket 流式推理"""
import json
import threading
import traceback
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Dict, Any, List, Optional

from api.sessions import sessions

# 延迟导入避免循环依赖
_agent = None
_graph_store = None
_tbox = None


def get_agent():
    global _agent
    if _agent is None:
        from agent.graph import WMSAgent
        _agent = WMSAgent()
    return _agent


def get_graph_store():
    global _graph_store
    if _graph_store is None:
        ag = get_agent()
        _graph_store = ag.graph_store
    return _graph_store


def get_tbox():
    global _tbox
    if _tbox is None:
        ag = get_agent()
        _tbox = ag.tbox
    return _tbox


# ── FastAPI App ──

app = FastAPI(
    title="WMS 语义化智能仓储 Agent",
    description="基于 TBox/ABox 多跳推理的智能仓储管理系统",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── 数据模型 ──

class QueryRequest(BaseModel):
    query: str
    session_id: str = ""


class QueryResponse(BaseModel):
    intent: str
    goal_keywords: List[str]
    anchor_entity_type: str
    anchor_entity_key: str
    path_description: str
    path_status: str
    final_answer: str
    recommendations: List[str]
    confidence: float
    reasoning_steps: List[str]
    query_results: List[Dict[str, Any]] = []
    trajectory: List[Dict[str, Any]] = []   # ReAct 推理图轨迹（时序节点/边）
    visited: List[str] = []                 # 游走访问过的节点


class GraphData(BaseModel):
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]
    node_count: int
    edge_count: int


class InstanceData(BaseModel):
    entity_type: str
    instance_key: str
    properties: Dict[str, Any]


# ── REST 端点 ──

@app.get("/health")
async def health():
    return {"status": "ok", "service": "WMS Agent"}


@app.get("/api/graph")
async def get_graph() -> GraphData:
    """获取完整图数据（TBox + ABox 节点和边）"""
    store = get_graph_store()
    g = store.get_graph()
    nodes = []
    for n, attrs in g.nodes(data=True):
        node_data = {"id": n}
        for k, v in attrs.items():
            if isinstance(v, (str, int, float, bool, type(None))):
                node_data[k] = v
        nodes.append(node_data)
    
    edges = []
    for u, v, attrs in g.edges(data=True):
        edge_data = {"source": u, "target": v, "id": f"{u}->{v}"}
        for k, val in attrs.items():
            if isinstance(val, (str, int, float, bool, type(None))):
                edge_data[k] = val
        edges.append(edge_data)
    
    return GraphData(
        nodes=nodes,
        edges=edges,
        node_count=store.node_count(),
        edge_count=store.edge_count(),
    )


@app.get("/api/tbox")
async def get_tbox_data():
    """获取 TBox 邻接表"""
    tbox = get_tbox()
    adj = {}
    for src_type, edges in tbox.adjacency.items():
        adj[src_type] = [
            {"target": e["target"], "rel": e["rel"], "label": e["label"]}
            for e in edges
        ]
    return {"adjacency": adj, "entity_types": sorted(adj.keys())}


@app.get("/api/instances")
async def list_instances(entity_type: Optional[str] = None) -> List[InstanceData]:
    """列出所有 ABox 实例"""
    store = get_graph_store()
    results = store.query(entity_type) if entity_type else []
    if not entity_type:
        # 列出所有类型
        all_results = []
        for node, attrs in store.get_graph().nodes(data=True):
            all_results.append(InstanceData(
                entity_type=attrs.get("entity_type", "Unknown"),
                instance_key=attrs.get("instance_key", node),
                properties={k: v for k, v in attrs.items() 
                           if isinstance(v, (str, int, float, bool)) and k != "instance_key"},
            ))
        return all_results
    
    return [
        InstanceData(
            entity_type=r.entity_type,
            instance_key=r.instance_key,
            properties=r.properties,
        )
        for r in results
    ]


@app.get("/api/instance/{key:path}")
async def get_instance(key: str):
    """获取单个实例详情"""
    store = get_graph_store()
    # 分割 entity_type:rest
    parts = key.split(":", 1)
    if len(parts) != 2:
        return JSONResponse({"error": "invalid key format"}, status_code=400)
    
    entity_type = parts[0]
    results = store.query(entity_type)
    for r in results:
        if r.instance_key == key:
            return {
                "instance_key": r.instance_key,
                "entity_type": r.entity_type,
                "properties": r.properties,
            }
    
    return JSONResponse({"error": "not found"}, status_code=404)


@app.post("/api/query", response_model=QueryResponse)
async def query(req: QueryRequest):
    """执行 ReAct Agent 查询（支持多轮对话 session_id）"""
    agent = get_agent()
    history = None
    if req.session_id:
        session = sessions.get(req.session_id)
        if session:
            history = session["history"]
    result = agent.query(req.query) if not history else _collect_stream_result(agent, req.query, history)

    if req.session_id and result.get("messages"):
        sessions.append_history(req.session_id, result["messages"])

    return QueryResponse(
        intent=result.get("intent", ""),
        goal_keywords=result.get("goal_keywords", []),
        anchor_entity_type=result.get("anchor_entity_type", ""),
        anchor_entity_key=result.get("anchor_entity_key", ""),
        path_description=result.get("path_description", ""),
        path_status=result.get("path_status", ""),
        final_answer=result.get("final_answer", ""),
        recommendations=result.get("recommendations", []),
        confidence=result.get("confidence", 0.0),
        reasoning_steps=result.get("reasoning_steps", []),
        query_results=result.get("query_results", []),
        trajectory=result.get("trajectory", []),
        visited=result.get("visited", []),
    )


def _collect_stream_result(agent, query_text: str, history: list) -> dict:
    """从流式生成器收集最终结果"""
    result = None
    for event in agent.react.query_stream(query_text, history=history):
        if event["type"] == "done":
            result = event["data"]
    return result or {}


# ── WebSocket 流式推理 ──

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket: 实时推理流推送 + 多轮对话"""
    await websocket.accept()
    session_id = sessions.create()
    await websocket.send_json({"type": "connected", "data": {"session_id": session_id}})
    print(f"[WS] session={session_id} connected")

    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            action = msg.get("action", "?")
            print(f"[WS] received action={action} keys={list(msg.keys())}")

            if msg.get("action") == "query":
                query_text = msg["query"]
                print(f"[WS] query: {query_text[:60]}...")
                sid = msg.get("session_id", session_id)
                if sid != session_id:
                    session_id = sid

                session = sessions.get(session_id)
                history = session["history"] if session else []

                agent = get_agent()
                if agent.react is None:
                    await websocket.send_json({
                        "type": "error",
                        "data": f"配置错误：{agent._react_error}"
                    })
                    continue

                # ── Queue 模式 ──
                import asyncio as aio
                import queue as qmod
                event_queue = qmod.Queue()
                final_result = [None]
                stream_alive = [True]

                def run_stream():
                    print(f"[STREAM] thread start query={query_text[:40]}")
                    try:
                        for event in agent.react.query_stream(query_text, history=history):
                            event_queue.put(event)
                            print(f"[STREAM] put type={event['type']}")
                            if event["type"] == "done":
                                final_result[0] = event["data"]
                    except Exception as e:
                        print(f"[STREAM] error: {e}")
                        traceback.print_exc()
                        event_queue.put({"type": "error", "data": str(e)})
                    finally:
                        event_queue.put({"type": "__eos__"})
                        stream_alive[0] = False
                        print(f"[STREAM] thread end, queue size={event_queue.qsize()}")

                threading.Thread(target=run_stream, daemon=True).start()
                print(f"[CONSUME] start consuming, alive=True")

                while stream_alive[0] or not event_queue.empty():
                    try:
                        evt = event_queue.get_nowait()
                    except qmod.Empty:
                        await aio.sleep(0.1)
                        continue
                    if evt.get("type") == "__eos__":
                        print(f"[CONSUME] got __eos__, remaining={event_queue.qsize()}")
                        break
                    try:
                        print(f"[WS] sending type={evt.get('type')}")
                        await websocket.send_json(evt)
                    except WebSocketDisconnect:
                        print(f"[WS] WebSocketDisconnect during send, draining queue")
                        stream_alive[0] = False
                        break
                    except Exception as se:
                        print(f"[WS] send_json error: {se}")
                        traceback.print_exc()
                        stream_alive[0] = False
                        break

                # 兜底 drain
                while not event_queue.empty():
                    try:
                        evt = event_queue.get_nowait()
                        if evt.get("type") in ("__eos__", ):
                            break
                        print(f"[WS] drain sending type={evt.get('type')}")
                        await websocket.send_json(evt)
                    except Exception:
                        break

                print(f"[CONSUME] done, queue empty={event_queue.empty()}")

                # 保存对话历史
                if final_result[0]:
                    msgs = final_result[0].get("messages", [])
                    sessions.append_history(session_id, msgs)

            elif msg.get("action") == "new_session":
                sessions.close(session_id)
                session_id = sessions.create()
                await websocket.send_json({"type": "session", "data": {"session_id": session_id}})

            elif msg.get("action") == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        print(f"[WS] client disconnected session={session_id}")
    except Exception as e:
        print(f"[WS] unhandled error: {e}")
        traceback.print_exc()
    finally:
        sessions.close(session_id)
        print(f"[WS] session={session_id} closed")


# ── 静态文件 & SPA 回退 ──

import os as _os
from fastapi.staticfiles import StaticFiles

_STATIC_DIR = _os.environ.get("STATIC_DIR", "")
if not _STATIC_DIR:
    _candidates = [
        _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "frontend_web", "dist"),
        _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "frontend_web", "dist"),
    ]
    for _c in _candidates:
        if _os.path.isdir(_c) and _os.path.isfile(_os.path.join(_c, "index.html")):
            _STATIC_DIR = _os.path.normpath(_c)
            break

if _STATIC_DIR and _os.path.isdir(_STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=_os.path.join(_STATIC_DIR, "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        index_path = _os.path.join(_STATIC_DIR, "index.html")
        if _os.path.isfile(index_path):
            from fastapi.responses import FileResponse
            return FileResponse(index_path)
        return JSONResponse({"error": "frontend not built"}, status_code=404)


# ── 启动入口 ──

def main():
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8501)


if __name__ == "__main__":
    main()
