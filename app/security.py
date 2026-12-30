"""密码哈希。沿用 bcrypt，保证能与现有数据库里的旧哈希互相校验。"""
import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(str(password).encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def check_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(str(password).encode('utf-8'), str(password_hash).encode('utf-8'))
    except (ValueError, TypeError):
        return False