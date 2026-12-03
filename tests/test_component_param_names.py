"""Regression tests for align_components and duplicate_component schema parameters (#407)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pcbnew
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "python"))

pytestmark = pytest.mark.unit

from commands import component as component_mod  # noqa: E402
from commands.component import ComponentCommands  # noqa: E402


class _Angle:
    def __init__(self, deg: float = 0.0):
        self._deg = float(deg)

    def AsDegrees(self) -> float:
        return self._deg


class _Point:
    def __init__(self, x: int = 0, y: int = 0):
        self.x = int(x)
        self.y = int(y)


class _Footprint:
    def __init__(self, ref: str, x_mm: float = 0.0, y_mm: float = 0.0, value: str = "10k"):
        self._ref = ref
        self._pos = _Point(round(x_mm * 1_000_000), round(y_mm * 1_000_000))
        self._orient = _Angle(0.0)
        self._value = value
        self._layer = 0
        self._fpid = "Resistor_SMD:R_0603"

    def GetReference(self) -> str:
        return self._ref

    def SetReference(self, ref: str) -> None:
        self._ref = ref

    def GetPosition(self) -> _Point:
        return self._pos

    def SetPosition(self, pt) -> None:
        self._pos = _Point(pt.x, pt.y)

    def GetOrientation(self) -> _Angle:
        return self._orient

    def SetOrientation(self, angle) -> None:
        self._orient = angle

    def GetValue(self) -> str:
        return self._value

    def SetValue(self, val: str) -> None:
        self._value = val

    def GetLayer(self) -> int:
        return self._layer

    def SetLayer(self, layer: int) -> None:
        self._layer = layer

    def GetFPID(self) -> str:
        return self._fpid

    def SetFPID(self, fpid: str) -> None:
        self._fpid = fpid

    def GetFPIDAsString(self) -> str:
        return self._fpid

    def Pads(self):
        return []


class _Board:
    def __init__(self, footprints=None):
        self._footprints = list(footprints or [])

    def FindFootprintByReference(self, ref: str):
        for fp in self._footprints:
            if fp.GetReference() == ref:
                return fp
        return None

    def Add(self, fp) -> None:
        self._footprints.append(fp)

    def GetLayerName(self, layer_id: int) -> str:
        return "F.Cu" if layer_id == 0 else "B.Cu"


@pytest.fixture
def patched_pcbnew(monkeypatch):
    monkeypatch.setattr(pcbnew, "VECTOR2I", lambda x, y: _Point(x, y))
    monkeypatch.setattr(pcbnew, "EDA_ANGLE", lambda deg, unit=None: _Angle(deg))
    monkeypatch.setattr(pcbnew, "FOOTPRINT", lambda board: _Footprint(""))
    return component_mod


def test_align_components_uses_alignmentType_referenceComponent_and_spacing(patched_pcbnew):
    r1 = _Footprint("R1", x_mm=10.0, y_mm=20.0)
    r2 = _Footprint("R2", x_mm=18.0, y_mm=30.0)
    r3 = _Footprint("R3", x_mm=40.0, y_mm=50.0)
    board = _Board([r1, r2, r3])

    res = ComponentCommands(board).align_components(
        {
            "references": ["R1", "R2", "R3"],
            "alignmentType": "horizontal",
            "referenceComponent": "R2",
            "spacing": 5.0,
        }
    )
    assert res["success"], res
    assert [r.GetPosition().y for r in (r1, r2, r3)] == [30_000_000, 30_000_000, 30_000_000]
    assert [r.GetPosition().x for r in (r1, r2, r3)] == [10_000_000, 15_000_000, 20_000_000]


def test_align_components_accepts_jsonrpc_direction_and_grid(patched_pcbnew):
    r1 = _Footprint("R1", x_mm=10.0, y_mm=20.0)
    r2 = _Footprint("R2", x_mm=30.0, y_mm=5.0)
    board = _Board([r1, r2])

    res_v = ComponentCommands(board).align_components(
        {"references": ["R1", "R2"], "direction": "vertical"}
    )
    assert res_v["success"], res_v
    assert r1.GetPosition().x == r2.GetPosition().x == 20_000_000

    c1 = _Footprint("C1", x_mm=2.0, y_mm=3.0)
    c2 = _Footprint("C2", x_mm=4.0, y_mm=9.0)
    c3 = _Footprint("C3", x_mm=6.0, y_mm=7.0)
    c4 = _Footprint("C4", x_mm=8.0, y_mm=11.0)
    grid_board = _Board([c1, c2, c3, c4])
    res_g = ComponentCommands(grid_board).align_components(
        {
            "references": ["C1", "C2", "C3", "C4"],
            "alignmentType": "grid",
            "referenceComponent": "C1",
            "spacing": 4.0,
        }
    )
    assert res_g["success"], res_g
    coords = [
        (c.GetPosition().x // 1_000_000, c.GetPosition().y // 1_000_000) for c in (c1, c2, c3, c4)
    ]
    assert coords == [(2, 3), (6, 3), (2, 7), (6, 7)]


def test_duplicate_component_zod_offset_and_count(patched_pcbnew):
    r1 = _Footprint("R1", x_mm=10.0, y_mm=10.0)
    board = _Board([r1])

    res = ComponentCommands(board).duplicate_component(
        {
            "reference": "R1",
            "offset": {"x": 2.5, "y": -1.0, "unit": "mm"},
            "count": 3,
        }
    )
    assert res["success"], res
    assert res["count"] == 3
    refs = [c["reference"] for c in res["components"]]
    assert refs == ["R2", "R3", "R4"]
    positions = [(c["position"]["x"], c["position"]["y"]) for c in res["components"]]
    assert positions == [(12.5, 9.0), (15.0, 8.0), (17.5, 7.0)]


def test_duplicate_component_jsonrpc_sourceReference_and_offsets(patched_pcbnew):
    r1 = _Footprint("R1", x_mm=5.0, y_mm=6.0)
    board = _Board([r1])

    res = ComponentCommands(board).duplicate_component(
        {
            "sourceReference": "R1",
            "newReference": "R10",
            "offsetX": 4.0,
            "offsetY": -2.0,
        }
    )
    assert res["success"], res
    assert res["component"]["reference"] == "R10"
    assert res["component"]["position"] == {"x": 9.0, "y": 4.0, "unit": "mm"}
