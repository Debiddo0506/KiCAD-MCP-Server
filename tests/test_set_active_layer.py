"""Tests for set_active_layer handling when BOARD lacks SetActiveLayer (#633)."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent / "python"))

from commands.board.layers import BoardLayerCommands  # noqa: E402


class _BoardWithoutSetActiveLayer:
    """Minimal KiCad 9/10-like BOARD stub exposing layer queries without SetActiveLayer."""

    def __init__(self, enabled_layers: dict[str, int]):
        self._layers = enabled_layers

    def GetLayerID(self, name: str) -> int:
        return self._layers.get(name, -1)

    def IsLayerEnabled(self, layer_id: int) -> bool:
        return layer_id in self._layers.values()


def test_set_active_layer_without_swig_setter_returns_clear_unsupported_error() -> None:
    board = _BoardWithoutSetActiveLayer({"F.Cu": 0, "B.Cu": 31})
    result = BoardLayerCommands(board).set_active_layer({"layer": "B.Cu"})

    assert result["success"] is False
    assert result["supported"] is False
    assert "AttributeError" not in result["errorDetails"]
    assert "SetActiveLayer" in result["errorDetails"]
    assert result["layer"] == {"name": "B.Cu", "id": 31, "enabled": True}


def test_set_active_layer_unknown_or_disabled_still_reports_not_found() -> None:
    board = _BoardWithoutSetActiveLayer({"F.Cu": 0})
    cmds = BoardLayerCommands(board)

    unknown = cmds.set_active_layer({"layer": "NoSuch.Layer"})
    assert unknown["success"] is False
    assert unknown["message"] == "Layer not found"

    board.IsLayerEnabled = lambda _id: False  # type: ignore[method-assign]
    disabled = cmds.set_active_layer({"layer": "F.Cu"})
    assert disabled["success"] is False
    assert "not enabled" in disabled["errorDetails"]


def test_set_active_layer_with_setter_succeeds() -> None:
    board = MagicMock()
    board.GetLayerID.return_value = 31
    board.IsLayerEnabled.return_value = True

    result = BoardLayerCommands(board).set_active_layer({"layer": "B.Cu"})
    assert result == {
        "success": True,
        "message": "Set active layer to: B.Cu",
        "layer": {"name": "B.Cu", "id": 31},
    }
    board.SetActiveLayer.assert_called_once_with(31)
