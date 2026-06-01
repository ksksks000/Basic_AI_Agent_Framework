from tools.registry import tool


@tool(description="将文本翻译为指定语言，支持中英互译")
def translate(text: str, target_lang: str = "en") -> str:
    """
    简易翻译插件（模拟）。
    实际生产环境应接入翻译 API。
    """
    translations = {
        ("你好", "en"): "Hello",
        ("Hello", "zh"): "你好",
        ("谢谢", "en"): "Thank you",
        ("Thank you", "zh"): "谢谢",
        ("AI", "zh"): "人工智能",
    }

    key = (text, target_lang)
    if key in translations:
        return translations[key]

    return f"[Translation] {text} -> ({target_lang}) [simulated - connect real API for production]"
