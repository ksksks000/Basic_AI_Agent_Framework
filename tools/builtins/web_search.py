from tools.registry import tool


_MOCK_DATABASE = {
    "AI": "人工智能（Artificial Intelligence）是计算机科学的一个分支，致力于创建能够执行通常需要人类智能的任务的系统。主要领域包括机器学习、深度学习、自然语言处理和计算机视觉。",
    "Python": "Python 是一种高级编程语言，由 Guido van Rossum 于 1991 年创建。它以简洁易读的语法著称，广泛应用于 Web 开发、数据科学、AI 和自动化。",
    "天气": "模拟天气数据：北京 晴 25°C，上海 多云 22°C，广州 雨 28°C。此为模拟数据，非实时信息。",
    "ReAct": "ReAct（Reasoning + Acting）是一种将推理和行动结合的 AI 范式。Agent 通过交替进行思考（Thought）和行动（Action），从环境中获取观察（Observation），逐步解决复杂问题。",
    "DeepSeek": "DeepSeek 是一家中国 AI 公司，专注于大语言模型的研发。其 DeepSeek-V2 和 DeepSeek-Coder 系列模型在开源社区广受关注。",
}


@tool(description="模拟网络搜索，根据关键词在本地知识库中检索相关信息")
def web_search(query: str) -> str:
    """
    模拟网络搜索功能。
    Args:
        query: 搜索关键词
    Returns:
        搜索结果字符串
    """
    results = []
    for key, value in _MOCK_DATABASE.items():
        if key.lower() in query.lower() or any(
            word in value.lower() for word in query.lower().split()
        ):
            results.append(f"[{key}] {value}")

    if results:
        return "\n".join(results)

    return f"未找到与 '{query}' 相关的结果。已搜索的关键词: {list(_MOCK_DATABASE.keys())}"
