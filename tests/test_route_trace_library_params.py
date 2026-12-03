"""Regression tests for route_trace (netName/points) and list_libraries (search_paths) (#407)."""

from __future__ import annotations

import sys
from pathlib import Path

import pcbnew
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "python"))

pytestmark = pytest.mark.unit

from commands.library import LibraryCommands, LibraryManager  # noqa: E402
from commands.routing import RoutingCommands  # noqa: E402


class _Point:
    def __init__(self, x: int = 0, y: int = 0):
        self.x = int(x)
        self.y = int(y)


class _Track:
    def __init__(self, board):
        self.start = _Point()
        self.end = _Point()
        self.layer = 0
        self.width = 0
        self.net = None

    def SetStart(self, pt) -> None:
        self.start = pt

    def SetEnd(self, pt) -> None:
        self.end = pt

    def SetLayer(self, layer_id: int) -> None:
        self.layer = layer_id

    def SetWidth(self, w: int) -> None:
        self.width = w

    def GetWidth(self) -> int:
        return self.width

    def SetNet(self, net) -> None:
        self.net = net


class _NetsMap:
    def __init__(self, mapping):
        self._mapping = mapping

    def has_key(self, key: str) -> bool:
        return key in self._mapping

    def __getitem__(self, key: str):
        return self._mapping[key]


class _NetInfo:
    def __init__(self, mapping):
        self._map = _NetsMap(mapping)

    def NetsByName(self):
        return self._map


class _DesignSettings:
    def GetCurrentTrackWidth(self) -> int:
        return 250_000


class _Board:
    def __init__(self, nets=None):
        self.tracks = []
        self._netinfo = _NetInfo(nets or {})
        self._ds = _DesignSettings()

    def GetLayerID(self, name: str) -> int:
        return 0 if name == "F.Cu" else -1

    def IsLayerEnabled(self, layer_id: int) -> bool:
        return layer_id == 0

    def GetNetInfo(self):
        return self._netinfo

    def GetDesignSettings(self):
        return self._ds

    def Add(self, item) -> None:
        self.tracks.append(item)


def test_route_trace_honors_jsonrpc_netName_and_points(monkeypatch):
    monkeypatch.setattr(pcbnew, "PCB_TRACK", _Track)
    monkeypatch.setattr(pcbnew, "VECTOR2I", lambda x, y: _Point(x, y))

    net_obj = object()
    board = _Board(nets={"VCC": net_obj})
    cmds = RoutingCommands(board)

    res = cmds.route_trace(
        {
            "netName": "VCC",
            "layer": "F.Cu",
            "width": 0.3,
            "points": [[0.0, 0.0], [10.0, 0.0], [10.0, 5.0]],
        }
    )
    assert res["success"], res
    assert res["segmentCount"] == 2
    assert len(board.tracks) == 2
    assert all(t.net is net_obj for t in board.tracks)
    assert all(t.width == 300_000 for t in board.tracks)
    assert res["trace"]["start"]["x"] == 0.0
    assert res["trace"]["end"] == {"x": 10.0, "y": 5.0, "unit": "mm"}


def test_list_libraries_honors_search_paths(tmp_path, monkeypatch):
    custom_root = tmp_path / "custom_libs"
    (custom_root / "MyCustomSensors.pretty").mkdir(parents=True)
    direct_pretty = tmp_path / "DirectRelay.pretty"
    direct_pretty.mkdir(parents=True)

    monkeypatch.setattr(LibraryManager, "_get_global_fp_lib_table", lambda self: None)
    mgr = LibraryManager(project_path=tmp_path)
    cmds = LibraryCommands(mgr)

    res = cmds.list_libraries({"search_paths": [str(custom_root), str(direct_pretty)]})
    assert res["success"], res
    assert "MyCustomSensors" in res["libraries"]
    assert "DirectRelay" in res["libraries"]
