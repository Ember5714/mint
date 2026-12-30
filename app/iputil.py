"""IP 归一化、严格校验与掩码工具。"""
import ipaddress
import re

_RE_IPV4 = re.compile(r'^\d{1,3}(\.\d{1,3}){3}$')
_RE_IPV4_PORT = re.compile(r'^\d{1,3}(\.\d{1,3}){3}:\d+$')
_RE_IPV6_LITERAL = re.compile(r'^[\da-fA-F:]+$')
_RE_BRACKET = re.compile(r'^\[([^\]]+)\]')
_MAP_FIX = re.compile(r'^::ffff:', re.IGNORECASE)


def normalize_ip(raw):
    """把请求方 IP 规整为可存储/比较的形式：剥端口、去 IPv4-mapped 前缀、IPv6 小写。"""
    if not raw:
        return ''
    s = str(raw).strip()
    s = _MAP_FIX.sub('', s)
    if s.startswith('['):
        m = _RE_BRACKET.match(s)
        return m.group(1).lower() if m else s
    if _RE_IPV4.match(s):
        return s
    if _RE_IPV4_PORT.match(s):
        return s.rsplit(':', 1)[0]
    # 裸 IPv6 字面量（末尾的 :1 是地址的一部分，不是端口）
    if ':' in s and _RE_IPV6_LITERAL.match(s):
        return s.lower()
    return s


def valid_ip(raw):
    """严格校验并返回规范化 IP；非法输入返回空串。

    normalize_ip 对无法识别的字符串会原样返回，若直接入库会让任意文本
    进入 IP 字段（前端按属性渲染时会变成注入点），因此所有"接收 IP"的入口
    都必须走这里。
    """
    s = normalize_ip(raw)
    if not s:
        return ''
    try:
        return str(ipaddress.ip_address(s))
    except ValueError:
        return ''


def mask_ip(ip):
    """把 IPv4 的末两段打码（与旧实现一致）；非 IPv4（如 IPv6）原样返回。"""
    if not ip:
        return ''
    return re.sub(r'^(.*\.).*\..*$', r'\1*.*', ip)
