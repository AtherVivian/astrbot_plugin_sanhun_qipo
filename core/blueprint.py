"""把 βL 输出的紧凑建造指令展开成逐方块蓝图。

βL 只需要输出少量几何原语，避免让模型逐个列方块：
    {"op": "box",   "from": [x,y,z], "to": [x,y,z], "block": "minecraft:oak_planks", "hollow": true}
    {"op": "fill",  "from": [x,y,z], "to": [x,y,z], "block": "minecraft:stone"}
    {"op": "block", "at": [x,y,z], "block": "minecraft:oak_door"}
坐标相对 AI 角色面前的建造原点。
"""

from __future__ import annotations

import re

_BLOCK_RE = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_/.-]+$")
MAX_SPAN = 32


def _vec(v) -> tuple[int, int, int] | None:
    try:
        x, y, z = (int(round(float(c))) for c in v)
    except (TypeError, ValueError):
        return None
    if any(abs(c) > MAX_SPAN for c in (x, y, z)):
        return None
    return x, y, z


def _block_id(name) -> str | None:
    if not isinstance(name, str):
        return None
    name = name.strip().lower()
    if ":" not in name:
        name = "minecraft:" + name
    return name if _BLOCK_RE.match(name) else None


def expand(ops: list, limit: int) -> tuple[list[dict], list[str]]:
    """返回 (blocks, warnings)。blocks 按 y 由低到高排序，后写覆盖先写。"""
    cells: dict[tuple[int, int, int], str] = {}
    warnings: list[str] = []
    for op in ops if isinstance(ops, list) else []:
        if not isinstance(op, dict):
            continue
        kind = op.get("op")
        block = _block_id(op.get("block"))
        if not block:
            warnings.append(f"无效方块：{op.get('block')}")
            continue
        if kind == "block":
            p = _vec(op.get("at"))
            if p:
                cells[p] = block
            continue
        a, b = _vec(op.get("from")), _vec(op.get("to"))
        if not a or not b:
            warnings.append(f"无效坐标：{op}")
            continue
        (x0, x1), (y0, y1), (z0, z1) = (sorted((a[i], b[i])) for i in range(3))
        hollow = kind == "box" and op.get("hollow", True)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                for z in range(z0, z1 + 1):
                    if hollow and x0 < x < x1 and y0 < y < y1 and z0 < z < z1:
                        continue
                    cells[(x, y, z)] = block
                    if len(cells) > limit:
                        warnings.append(f"超过方块上限 {limit}，已截断")
                        return _to_list(cells), warnings
    return _to_list(cells), warnings


def _to_list(cells: dict) -> list[dict]:
    out = [{"dx": x, "dy": y, "dz": z, "block": b} for (x, y, z), b in cells.items()]
    out.sort(key=lambda c: (c["dy"], c["dx"], c["dz"]))
    return out
