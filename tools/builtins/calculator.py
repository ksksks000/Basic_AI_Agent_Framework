from tools.registry import tool


@tool(description="数学计算器，支持基本的四则运算和数学表达式求值")
def calculator(expression: str) -> str:
    """
    计算数学表达式。
    Args:
        expression: 数学表达式字符串，如 '2 + 3 * 4'
    Returns:
        计算结果字符串
    """
    allowed_chars = set("0123456789+-*/().% ")
    if not all(c in allowed_chars for c in expression):
        return f"[Error] 表达式包含不允许的字符: {expression}"

    try:
        result = eval(expression, {"__builtins__": {}}, {})
        return str(result)
    except ZeroDivisionError:
        return "[Error] 除数不能为零"
    except Exception as e:
        return f"[Error] 计算失败: {e}"
