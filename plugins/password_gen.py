from tools.registry import tool


@tool(description="生成指定长度的随机密码，包含大小写字母、数字和特殊字符")
def password_generator(length: int = 12) -> str:
    """
    密码生成器插件。
    """
    import random
    import string

    if length < 4:
        return "[Error] Password length must be at least 4"

    chars = string.ascii_letters + string.digits + "!@#$%&*"
    password = [
        random.choice(string.ascii_uppercase),
        random.choice(string.ascii_lowercase),
        random.choice(string.digits),
        random.choice("!@#$%&*"),
    ]
    password += [random.choice(chars) for _ in range(length - 4)]
    random.shuffle(password)
    return "".join(password)
