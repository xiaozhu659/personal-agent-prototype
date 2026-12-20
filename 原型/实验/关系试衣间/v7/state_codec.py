"""Explicit JSON codec for the isolated v1/v4 room domain state."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V1_ROOT = HERE.parent / "v1"
V4_ROOT = HERE.parent / "v4"
for path in (V1_ROOT, V4_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import models as _models  # noqa: E402
import protocol as _protocol  # noqa: E402


_DATACLASS_TYPES = {
    obj.__name__: obj
    for module in (_models, _protocol)
    for obj in vars(module).values()
    if isinstance(obj, type)
    and is_dataclass(obj)
    and obj.__name__ != "HumanControl"
}
_ENUM_TYPES = {
    obj.__name__: obj
    for module in (_models, _protocol)
    for obj in vars(module).values()
    if isinstance(obj, type) and issubclass(obj, Enum)
}
_ROOM_EXCLUDED = {"profiles", "agents", "_owner_capabilities"}
_MARKERS = {"$tuple", "$list", "$set", "$dict", "$dataclass", "$enum"}


class StateCodecError(ValueError):
    """Raised when persisted room state is not in the explicit codec."""


def encode_value(value: object) -> object:
    if isinstance(value, Enum):
        name = type(value).__name__
        if name not in _ENUM_TYPES:
            raise StateCodecError(f"不支持持久化枚举：{name}")
        return {"$enum": {"type": name, "value": value.value}}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        name = type(value).__name__
        if name not in _DATACLASS_TYPES:
            raise StateCodecError(f"不支持持久化数据类：{name}")
        return {
            "$dataclass": {
                "type": name,
                "fields": {
                    item.name: encode_value(getattr(value, item.name))
                    for item in fields(value)
                },
            }
        }
    if isinstance(value, tuple):
        return {"$tuple": [encode_value(item) for item in value]}
    if isinstance(value, list):
        return {"$list": [encode_value(item) for item in value]}
    if isinstance(value, set):
        return {"$set": [encode_value(item) for item in sorted(value, key=repr)]}
    if isinstance(value, dict):
        return {
            "$dict": [
                [encode_value(key), encode_value(item)]
                for key, item in value.items()
            ]
        }
    raise StateCodecError(f"不支持持久化值：{type(value).__name__}")


def decode_value(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if not isinstance(value, dict) or len(value) != 1:
        raise StateCodecError("持久化值必须是基本类型或单标记对象")
    marker, body = next(iter(value.items()))
    if marker not in _MARKERS:
        raise StateCodecError(f"未知持久化标记：{marker}")
    if marker == "$tuple":
        if not isinstance(body, list):
            raise StateCodecError("tuple 标记必须是列表")
        return tuple(decode_value(item) for item in body)
    if marker == "$list":
        if not isinstance(body, list):
            raise StateCodecError("list 标记必须是列表")
        return [decode_value(item) for item in body]
    if marker == "$set":
        if not isinstance(body, list):
            raise StateCodecError("set 标记必须是列表")
        return {decode_value(item) for item in body}
    if marker == "$dict":
        if not isinstance(body, list):
            raise StateCodecError("dict 标记必须是键值列表")
        result = {}
        for pair in body:
            if not isinstance(pair, list) or len(pair) != 2:
                raise StateCodecError("dict 标记包含无效键值对")
            key = decode_value(pair[0])
            if not isinstance(key, str):
                raise StateCodecError("房间状态字典只允许字符串键")
            result[key] = decode_value(pair[1])
        return result
    if marker == "$enum":
        if not isinstance(body, dict) or set(body) != {"type", "value"}:
            raise StateCodecError("enum 标记格式无效")
        enum_type = _ENUM_TYPES.get(body["type"])
        if enum_type is None:
            raise StateCodecError(f"未知枚举类型：{body['type']}")
        try:
            return enum_type(body["value"])
        except (TypeError, ValueError) as exc:
            raise StateCodecError(f"枚举值无效：{body['type']}") from exc
    if marker == "$dataclass":
        if not isinstance(body, dict) or set(body) != {"type", "fields"}:
            raise StateCodecError("dataclass 标记格式无效")
        cls = _DATACLASS_TYPES.get(body["type"])
        if cls is None:
            raise StateCodecError(f"未知数据类：{body['type']}")
        raw_fields = body["fields"]
        if not isinstance(raw_fields, dict):
            raise StateCodecError("dataclass 字段必须是对象")
        expected = {item.name for item in fields(cls)}
        if set(raw_fields) != expected:
            raise StateCodecError(f"{body['type']} 字段不完整或包含未知字段")
        try:
            return cls(**{key: decode_value(item) for key, item in raw_fields.items()})
        except (TypeError, ValueError) as exc:
            raise StateCodecError(f"{body['type']} 恢复失败") from exc
    raise StateCodecError(f"未处理的持久化标记：{marker}")


def encode_room(room) -> dict[str, object]:
    mutable = {}
    for key, value in room.__dict__.items():
        if key in _ROOM_EXCLUDED:
            continue
        mutable[key] = encode_value(value)
    return {
        "profiles": encode_value(room.profiles),
        "mutable": mutable,
    }


def restore_room(room_type, template_room, encoded: object):
    if not isinstance(encoded, dict) or set(encoded) != {"profiles", "mutable"}:
        raise StateCodecError("房间状态包装格式无效")
    profiles = decode_value(encoded["profiles"])
    mutable = encoded["mutable"]
    if not isinstance(profiles, dict) or not isinstance(mutable, dict):
        raise StateCodecError("房间画像或可变状态格式无效")
    room = room_type(profiles.values(), template_room.agents)
    for key, value in mutable.items():
        if key in _ROOM_EXCLUDED or key.startswith("__"):
            raise StateCodecError(f"房间状态不允许恢复字段：{key}")
        setattr(room, key, decode_value(value))
    return room


__all__ = [
    "StateCodecError",
    "decode_value",
    "encode_room",
    "encode_value",
    "restore_room",
]
