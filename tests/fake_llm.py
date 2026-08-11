# tests/fake_llm.py
"""ReAct 测试替身 LLM — 按预设脚本返回 tool_calls 决策。

【说明】仅用于单元/集成测试验证 ReAct 循环逻辑，不属于产品降级路径：
产品代码中无 DEEPSEEK_API_KEY 时 ReActAgent 构造直接抛错，不会走到任何规则兜底。

步骤格式：
  steps: [(tool_name, args_dict), ...]                              # 单工具调用
  steps: [[(tool_name, args_dict), (tool2, args2)], ...]             # 并行多工具调用
  steps: [("tool", {}), [("a", {}), ("b", {})], ("finish", {})]      # 混合
"""
import json
from types import SimpleNamespace


def _make_response(content: str, tool_calls):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class ScriptedLLM:
    """按步骤脚本返回 tool_calls 的 LLM 替身，模拟 OpenAI chat.completions.create"""

    def __init__(self, steps):
        """
        steps 元素可为：
          - (tool_name, args_dict): 单工具调用
          - [(tool_name, args_dict), ...]: 并行多工具调用
        最后一步通常是 ("finish", {"answer": ..., "confidence": ...})
        """
        self.steps = steps
        self.calls = []

    @property
    def chat(self):
        return self

    @property
    def completions(self):
        return self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        idx = min(len(self.calls) - 1, len(self.steps) - 1)
        step = self.steps[idx]
        if isinstance(step, tuple):
            step = [step]
        tcs = []
        for i, (name, args) in enumerate(step):
            tc = SimpleNamespace(
                id=f"call_{len(self.calls)}_{i}",
                function=SimpleNamespace(name=name,
                                         arguments=json.dumps(args, ensure_ascii=False)),
            )
            tcs.append(tc)
        names = ", ".join(s[0] for s in step)
        return _make_response(f"Thought: 执行工具 {names}", tcs)
