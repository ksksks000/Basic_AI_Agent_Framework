from datetime import datetime
from tools.registry import tool


@tool(description="获取当前日期和时间，返回格式化的时间字符串")
def get_current_time(format: str = "%Y-%m-%d %H:%M:%S") -> str:
    """
    获取当前日期和时间。
    Args:
        format: 时间格式字符串，默认为 '%Y-%m-%d %H:%M:%S'
    Returns:
        格式化的当前时间字符串
    """
    return datetime.now().strftime(format)
