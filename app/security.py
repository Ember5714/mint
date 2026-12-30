"""密码哈希。沿用 bcrypt，保证能与现有数据库里的旧哈希互相校验。"""
import bcrypt

# 用户不存在时也跑一次 bcrypt，抹平"账号是否存在"的响应时间差（防用户名枚举）
_DUMMY_HASH = bcrypt.hashpw(b'campus-wall-dummy-password', bcrypt.gensalt()).decode('utf-8')


def hash_password(password: str) -> str:
    return bcrypt.hashpw(str(password).encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def check_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(str(password).encode('utf-8'), str(password_hash).encode('utf-8'))
    except (ValueError, TypeError):
        return False


def verify_dummy(password: str) -> None:
    """恒定成本校验，仅用于消耗与真实校验相同的时间。"""
    check_password(password, _DUMMY_HASH)
