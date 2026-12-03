"""A scene as Vim3D exports it, written as a glTF binary (`.glb`) another renderer can read.

Vim3D's `export` writes the scene as it is drawn: each object's triangles and
materials, each light, each node's matrix at each frame, and the camera. This
writes that as glTF 2.0: one node for each of Vim3D's, a mesh for each that
has one, KHR_lights_punctual for the lights, a perspective camera looking as
Vim3D's does, and an animation sampled at every frame, frame N at N / fps
seconds, so a renderer that keys an imported animation by frame puts frame N
where Vim3D drew it.

Vim3D lights do not fade with distance, and a renderer that counts photons
does. So each point and spot light is given the strength that lights the
middle of the scene as brightly as `lux` says, a directional light that much
outright; how bright that looks is the receiving renderer's own.

The light colours a scene changes as it plays (Vim3D's `ref` and `register`
on a light's colour) are carried by KHR_animation_pointer, which not every
importer reads; the result's notes say when there were any.

Vim3D's colours are the screen's (sRGB), and glTF's are linear, so each is
converted on the way; the background is left as the screen's, in the scene's
extras, for the renderer to show as it is.

Nothing here needs more than NumPy.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

#: How brightly a light lights the middle of the scene, in lux, when the scene came from Vim3D.
LUX = 400.0

FLOAT, UINT = 5126, 5125
ARRAY = 34962


def glb(exported: Mapping[str, Any], target: str | Path, *, fps: int, aspect: float, start: int = 0,
        end: int | None = None, lux: float = LUX) -> dict[str, Any]:
    """Write `exported` (Vim3D's export, as read from its JSON) to `target`, frames `start` to `end`.

    Returns the frames written and notes for a person.
    """
    import numpy as np

    samples = exported.get("samples") or []
    if not samples:
        raise ValueError("the export has no frames in it")
    last = len(samples) - 1 if end is None else end
    if not 0 <= start <= last < len(samples):
        raise ValueError(f"frames {start} to {last} are not all in the export, which has {len(samples)}")
    kept = samples[start:last + 1]
    nodes_in = exported.get("nodes") or []
    builder = _Builder()
    notes: list[str] = []

    world = _worlds(nodes_in, kept[0]["matrices"])
    centre = _centre(nodes_in, world)

    nodes: list[dict[str, Any]] = []
    roots: list[int] = []
    lights: list[dict[str, Any]] = []
    light_of: dict[int, int] = {}
    for index, node in enumerate(nodes_in):
        out: dict[str, Any] = {"name": node.get("name") or f"node{index}"}
        out.update(_trs(np.array(kept[0]["matrices"][index], float).reshape(4, 4).T))
        if node.get("mesh"):
            out["mesh"] = _mesh(builder, node["mesh"], out["name"])
        nodes.append(out)
    for index, node in enumerate(nodes_in):
        parent = node.get("parent", -1)
        if parent is None or parent < 0:
            roots.append(index)
        else:
            nodes[parent].setdefault("children", []).append(index)
        if node.get("light"):
            light = node["light"]
            colour = (kept[0]["colors"][index] or [1, 1, 1])[:3]
            kind = light.get("type", "point")
            made: dict[str, Any] = {"name": nodes[index]["name"], "type": kind,
                                    "color": [_light(c) for c in colour]}
            where = world[index][:3, 3]
            if kind == "directional":
                made["intensity"] = lux
            else:
                far = float(np.linalg.norm(centre - where)) or 1.0
                made["intensity"] = lux * far * far
            if kind == "spot":
                cone = math.radians(min(max(float(light.get("cutoff", 45.0)), 1.0), 89.0))
                made["spot"] = {"innerConeAngle": 0.0, "outerConeAngle": cone}
            lights.append(made)
            light_of[index] = len(lights) - 1
            # glTF lights shine down their node's -Z: a child node turned to shine where Vim3D's does.
            aim = _aim(kind, light, world[index])
            child = {"name": nodes[index]["name"] + "-light", "extensions": {
                "KHR_lights_punctual": {"light": len(lights) - 1}}}
            if aim is not None:
                child["rotation"] = aim
            nodes.append(child)
            nodes[index].setdefault("children", []).append(len(nodes) - 1)

    camera_node = _camera(nodes, kept[0], exported.get("camera") or {}, aspect)
    roots.append(camera_node)

    animation = _animation(builder, nodes, nodes_in, kept, camera_node, light_of, fps, start) if len(kept) > 1 else None
    if animation and animation.pop("colours", False):
        notes.append("light colours that change as the scene plays are carried by KHR_animation_pointer; a "
                     "renderer that does not read it holds them at the first frame")

    document: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "constructive-media vim3d bridge"},
        "scene": 0,
        "scenes": [{"name": "vim3d", "nodes": roots,
                    "extras": {"background": [_unit(c) for c in (exported.get("background") or [0, 0, 0, 1])]}}],
        "nodes": nodes,
        "cameras": [nodes[camera_node].pop("_camera")],
    }
    if builder.meshes:
        document["meshes"] = builder.meshes
        document["materials"] = builder.materials
    extensions = []
    if lights:
        document["extensions"] = {"KHR_lights_punctual": {"lights": lights}}
        extensions.append("KHR_lights_punctual")
    if animation:
        document["animations"] = [animation]
        if any(c["target"].get("extensions") for c in animation["channels"]):
            extensions.append("KHR_animation_pointer")
    if extensions:
        document["extensionsUsed"] = extensions
    document["accessors"] = builder.accessors
    document["bufferViews"] = builder.views
    binary = bytes(builder.data)
    document["buffers"] = [{"byteLength": len(binary)}]
    _write(Path(target), document, binary)
    return {"start": start, "end": last, "nodes": len(nodes_in), "lights": len(lights), "notes": notes}


def example(frames: int = 3) -> dict[str, Any]:
    """A cube turning under a light, seen by a camera, as Vim3D would export it: the least worth rendering."""
    corners = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    sides = [((0, 3, 2, 1), (0, 0, -1)), ((4, 5, 6, 7), (0, 0, 1)), ((0, 1, 5, 4), (0, -1, 0)),
             ((3, 7, 6, 2), (0, 1, 0)), ((0, 4, 7, 3), (-1, 0, 0)), ((1, 2, 6, 5), (1, 0, 0))]
    positions, normals = [], []
    for quad, normal in sides:
        for k in (0, 1, 2, 0, 2, 3):
            positions += [c * 2 for c in corners[quad[k]]]
            normals += list(normal)
    cube = [{"diffuse": [0.9, 0.3, 0.2, 1], "specular": [0.2, 0.2, 0.2, 1], "emission": [0, 0, 0, 1],
             "shininess": 40, "positions": positions, "normals": normals}]
    samples = []
    for f in range(frames):
        turn = math.radians(25 * f)
        c, s = math.cos(turn), math.sin(turn)
        samples.append({
            "matrices": [[c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1],
                         [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 6, 10, -8, 1]],
            "colors": [[0.9, 0.3, 0.2, 1], [1, 1, 1, 1]],
            "eye": [0, 4, -12], "focus": [0, 0, 0], "up": [0, 1, 0], "fovy": 45,
        })
    return {"vim3d": 1, "frames": frames, "background": [0.05, 0.05, 0.08, 1],
            "nodes": [{"name": "cube", "parent": -1, "mesh": cube},
                      {"name": "lamp", "parent": -1, "light": {"type": "point", "cutoff": 180,
                                                               "direction": [0, -1, 0], "ambient": [0, 0, 0, 1]}}],
            "camera": {"name": "Cam0", "znear": 0.1, "zfar": 500}, "samples": samples}


def read(path: str | Path) -> tuple[dict[str, Any], bytes]:
    """The JSON and the binary of a `.glb`, for checking one."""
    data = Path(path).read_bytes()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise ValueError(f"{path} is not a glTF 2.0 binary")
    size, kind = struct.unpack_from("<I4s", data, 12)
    document = json.loads(data[20:20 + size].decode("utf-8"))
    binary = b""
    if 20 + size < len(data):
        bsize, bkind = struct.unpack_from("<I4s", data, 20 + size)
        binary = data[28 + size:28 + size + bsize]
    return document, binary


class _Builder:
    """The buffer, its views and accessors, the meshes and materials, as they are added."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.views: list[dict[str, Any]] = []
        self.accessors: list[dict[str, Any]] = []
        self.meshes: list[dict[str, Any]] = []
        self.materials: list[dict[str, Any]] = []
        self._materials: dict[str, int] = {}

    def accessor(self, values: Any, kind: str, *, bounds: bool = False, target: int | None = None) -> int:
        import numpy as np

        values = np.ascontiguousarray(values, dtype=np.float32)
        while len(self.data) % 4:
            self.data.append(0)
        view = {"buffer": 0, "byteOffset": len(self.data), "byteLength": values.nbytes}
        if target:
            view["target"] = target
        self.data += values.tobytes()
        self.views.append(view)
        width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[kind]
        shaped = values.reshape(-1, width)
        made: dict[str, Any] = {"bufferView": len(self.views) - 1, "componentType": FLOAT,
                                "count": len(shaped), "type": kind}
        if bounds or kind == "SCALAR":
            made["min"] = [float(v) for v in shaped.min(axis=0)]
            made["max"] = [float(v) for v in shaped.max(axis=0)]
        self.accessors.append(made)
        return len(self.accessors) - 1

    def material(self, part: Mapping[str, Any]) -> int:
        given = [_unit(c) for c in (part.get("diffuse") or [0.8, 0.8, 0.8, 1])]
        diffuse = [_light(c) for c in given[:3]] + [given[3] if len(given) > 3 else 1.0]
        emission = [_light(c) for c in (part.get("emission") or [0, 0, 0, 1])][:3]
        shine = max(float(part.get("shininess") or 0.0), 0.0)
        made = {"pbrMetallicRoughness": {"baseColorFactor": diffuse, "metallicFactor": 0.0,
                                         # Phong's shininess as a roughness, as is usual between the two.
                                         "roughnessFactor": round(min(1.0, math.sqrt(2.0 / (shine + 2.0))), 4)},
                "emissiveFactor": emission,
                # Vim3D lights both sides of a face, and so does this.
                "doubleSided": True}
        if diffuse[3] < 1:
            made["alphaMode"] = "BLEND"
        key = json.dumps(made, sort_keys=True)
        if key not in self._materials:
            self.materials.append({"name": f"vim3d{len(self.materials)}", **made})
            self._materials[key] = len(self.materials) - 1
        return self._materials[key]


def _mesh(builder: _Builder, parts: Sequence[Mapping[str, Any]], name: str) -> int:
    import numpy as np

    primitives = []
    for part in parts:
        positions = np.asarray(part["positions"], np.float32).reshape(-1, 3)
        normals = np.asarray(part["normals"], np.float32).reshape(-1, 3)
        length = np.linalg.norm(normals, axis=1, keepdims=True)
        normals = np.where(length > 1e-6, normals / np.maximum(length, 1e-6), np.array([0, 1, 0], np.float32))
        if not len(positions):
            continue
        # Vim3D draws both sides of every face, so its faces need not all wind one way. A triangle that winds
        # against its own normals is turned round, so a renderer that trusts the winding shades it right.
        corners = positions.reshape(-1, 3, 3)
        facing = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        against = np.einsum("ij,ij->i", facing, normals.reshape(-1, 3, 3).sum(axis=1)) < 0
        if against.any():
            order = np.arange(len(positions)).reshape(-1, 3)
            order[against] = order[against][:, ::-1]
            positions, normals = positions[order.ravel()], normals[order.ravel()]
        primitives.append({"attributes": {"POSITION": builder.accessor(positions, "VEC3", bounds=True, target=ARRAY),
                                          "NORMAL": builder.accessor(normals, "VEC3", target=ARRAY)},
                           "material": builder.material(part)})
    builder.meshes.append({"name": name, "primitives": primitives})
    return len(builder.meshes) - 1


def _worlds(nodes: Sequence[Mapping[str, Any]], matrices: Sequence[Sequence[float]]) -> list[Any]:
    import numpy as np

    worlds: list[Any] = []
    for index, node in enumerate(nodes):
        local = np.array(matrices[index], float).reshape(4, 4).T
        parent = node.get("parent", -1)
        worlds.append(local if parent is None or parent < 0 else worlds[parent] @ local)
    return worlds


def _centre(nodes: Sequence[Mapping[str, Any]], world: Sequence[Any]) -> Any:
    """The middle of everything drawn, at the first frame."""
    import numpy as np

    points = []
    for index, node in enumerate(nodes):
        for part in node.get("mesh") or []:
            corners = np.asarray(part["positions"], float).reshape(-1, 3)
            if len(corners):
                low, high = corners.min(axis=0), corners.max(axis=0)
                for p in (low, high):
                    points.append((world[index] @ np.append(p, 1.0))[:3])
    if not points:
        return np.zeros(3)
    held = np.array(points)
    return (held.min(axis=0) + held.max(axis=0)) / 2


def _trs(matrix: Any) -> dict[str, list[float]]:
    """A 4x4 matrix as glTF's translation, rotation and scale."""
    import numpy as np

    move = matrix[:3, 3]
    basis = matrix[:3, :3]
    scale = np.linalg.norm(basis, axis=0)
    if np.linalg.det(basis) < 0:
        scale[0] = -scale[0]
    turn = basis / np.where(np.abs(scale) > 1e-9, scale, 1.0)
    told: dict[str, list[float]] = {}
    if np.any(np.abs(move) > 1e-9):
        told["translation"] = [float(v) for v in move]
    quaternion = _quaternion(turn)
    if abs(quaternion[3]) < 1 - 1e-9:
        told["rotation"] = quaternion
    if np.any(np.abs(scale - 1) > 1e-9):
        told["scale"] = [float(v) for v in scale]
    return told


def _quaternion(m: Any) -> list[float]:
    """A rotation matrix as x, y, z, w."""
    trace = m[0, 0] + m[1, 1] + m[2, 2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s]
    size = math.sqrt(sum(v * v for v in q)) or 1.0
    q = [float(v / size) for v in q]
    return q if q[3] >= 0 else [-v for v in q]


def _looking(eye: Sequence[float], focus: Sequence[float], up: Sequence[float]) -> Any:
    """The world matrix of a camera at `eye` looking at `focus`, glTF's way: looking down its own -Z."""
    import numpy as np

    eye, focus, up = (np.asarray(v, float) for v in (eye, focus, up))
    back = eye - focus
    back = back / (np.linalg.norm(back) or 1.0)
    side = np.cross(up, back)
    if np.linalg.norm(side) < 1e-9:
        side = np.cross([0.0, 0.0, 1.0] if abs(back[1]) > 0.9 else [0.0, 1.0, 0.0], back)
    side = side / np.linalg.norm(side)
    top = np.cross(back, side)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = side, top, back, eye
    return m


def _camera(nodes: list[dict[str, Any]], first: Mapping[str, Any], camera: Mapping[str, Any], aspect: float) -> int:
    node = {"name": camera.get("name") or "camera", "camera": 0,
            "_camera": {"type": "perspective", "name": camera.get("name") or "camera", "perspective": {
                "yfov": math.radians(float(first.get("fovy") or 45.0)), "aspectRatio": aspect,
                "znear": max(float(camera.get("znear") or 0.1), 1e-4), "zfar": float(camera.get("zfar") or 500.0)}}}
    node.update(_trs(_looking(first.get("eye", [0, 0, 10]), first.get("focus", [0, 0, 0]), first.get("up", [0, 1, 0]))))
    nodes.append(node)
    return len(nodes) - 1


def _aim(kind: str, light: Mapping[str, Any], world: Any) -> list[float] | None:
    """The turn that points a child's -Z where a Vim3D light shines, in its node's own space; None for none."""
    import numpy as np

    if kind == "spot":
        towards = np.asarray(light.get("direction") or [0, 0, -1], float)
    elif kind == "directional":
        where = world[:3, 3]
        towards = -where if np.linalg.norm(where) > 1e-9 else np.array([0.0, -1.0, 0.0])
        towards = np.linalg.inv(world[:3, :3]) @ towards if abs(np.linalg.det(world[:3, :3])) > 1e-12 else towards
    else:
        return None
    towards = towards / (np.linalg.norm(towards) or 1.0)
    frm = np.array([0.0, 0.0, -1.0])
    axis = np.cross(frm, towards)
    dot = float(np.clip(frm @ towards, -1, 1))
    if np.linalg.norm(axis) < 1e-9:
        return None if dot > 0 else [0.0, 1.0, 0.0, 0.0]
    axis = axis / np.linalg.norm(axis)
    half = math.acos(dot) / 2
    return [float(v) for v in axis * math.sin(half)] + [math.cos(half)]


def _animation(builder: _Builder, nodes: list[dict[str, Any]], nodes_in: Sequence[Mapping[str, Any]],
               kept: Sequence[Mapping[str, Any]], camera_node: int, light_of: Mapping[int, int],
               fps: int, start: int = 0) -> dict[str, Any] | None:
    """Every node, the camera and each light's colour, keyed at each frame where they change."""
    import numpy as np

    count = len(kept)
    # Frame N is at N / fps, whichever frame the stretch starts on, so a part of a range keys where the whole would.
    times = builder.accessor((start + np.arange(count, dtype=np.float32)) / fps, "SCALAR")
    samplers: list[dict[str, Any]] = []
    channels: list[dict[str, Any]] = []
    colours = False

    def keyed(target: dict[str, Any], values: Any, kind: str) -> None:
        samplers.append({"input": times, "output": builder.accessor(values, kind), "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": target})

    def track(node: int, matrices: Sequence[Any]) -> None:
        parts = [_full_trs(m) for m in matrices]
        moves = np.array([p[0] for p in parts])
        turns = np.array([p[1] for p in parts])
        for k in range(1, count):
            if float(turns[k] @ turns[k - 1]) < 0:
                turns[k] = -turns[k]
        scales = np.array([p[2] for p in parts])
        for path, values, kind in (("translation", moves, "VEC3"), ("rotation", turns, "VEC4"),
                                   ("scale", scales, "VEC3")):
            if np.ptp(values, axis=0).max() > 1e-6:
                keyed({"node": node, "path": path}, values, kind)

    for index in range(len(nodes_in)):
        track(index, [np.array(s["matrices"][index], float).reshape(4, 4).T for s in kept])
        if index in light_of:
            seen = np.array([[_light(c) for c in (s["colors"][index] or [1, 1, 1])[:3]] for s in kept], np.float32)
            if np.ptp(seen, axis=0).max() > 1e-6:
                colours = True
                keyed({"path": "pointer", "extensions": {"KHR_animation_pointer": {
                    "pointer": f"/extensions/KHR_lights_punctual/lights/{light_of[index]}/color"}}}, seen, "VEC3")
    track(camera_node, [_looking(s.get("eye", [0, 0, 10]), s.get("focus", [0, 0, 0]), s.get("up", [0, 1, 0]))
                        for s in kept])
    if not channels:
        return None
    return {"name": "vim3d", "samplers": samplers, "channels": channels, "colours": colours}


def _full_trs(matrix: Any) -> tuple[list[float], list[float], list[float]]:
    told = _trs(matrix)
    return (told.get("translation", [0.0, 0.0, 0.0]), told.get("rotation", [0.0, 0.0, 0.0, 1.0]),
            told.get("scale", [1.0, 1.0, 1.0]))


def _unit(value: Any) -> float:
    return float(min(max(float(value), 0.0), 1.0))


def _light(value: Any) -> float:
    """A screen (sRGB) colour value, as Vim3D's are, as the linear value glTF's colours are."""
    c = _unit(value)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _write(target: Path, document: Mapping[str, Any], binary: bytes) -> None:
    text = json.dumps(document, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    total = 12 + 8 + len(text) + 8 + len(binary)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as out:
        out.write(struct.pack("<4sII", b"glTF", 2, total))
        out.write(struct.pack("<I4s", len(text), b"JSON") + text)
        out.write(struct.pack("<I4s", len(binary), b"BIN\0") + binary)
