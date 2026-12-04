"""Tests for connect_to_net power-symbol placement on hierarchical sheets (#634)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "python"))

from commands.connection_schematic import ConnectionManager  # noqa: E402

_POWER_1V8_LIB = """(symbol "power:+1V8"
      (power)
      (pin_numbers (hide yes))
      (pin_names (offset 0) (hide yes))
      (exclude_from_sim no)
      (in_bom yes)
      (on_board yes)
      (property "Reference" "#PWR" (at 0 -3.81 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Value" "+1V8" (at 0 3.556 0) (effects (font (size 1.27 1.27))))
      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Description" "Power symbol creates a global label with name +1V8" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (symbol "+1V8_0_1"
        (polyline (pts (xy -0.762 1.27) (xy 0 2.54)) (stroke (width 0) (type default)) (fill (type none)))
        (polyline (pts (xy 0 2.54) (xy 0.762 1.27)) (stroke (width 0) (type default)) (fill (type none)))
        (polyline (pts (xy 0 0) (xy 0 2.54)) (stroke (width 0) (type default)) (fill (type none)))
      )
      (symbol "+1V8_1_1"
        (pin power_in line (at 0 0 90) (length 0) (hide yes)
          (name "~" (effects (font (size 1.27 1.27))))
          (number "1" (effects (font (size 1.27 1.27))))
        )
      )
      (embedded_fonts no)
    )"""

_RESISTOR_LIB = """(symbol "Device:R"
      (pin_numbers (hide yes))
      (pin_names (offset 0))
      (exclude_from_sim no)
      (in_bom yes)
      (on_board yes)
      (property "Reference" "R" (at 2.032 0 90) (effects (font (size 1.27 1.27))))
      (property "Value" "R" (at 0 0 90) (effects (font (size 1.27 1.27))))
      (property "Footprint" "" (at -1.778 0 90) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (symbol "R_0_1"
        (rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none)))
      )
      (symbol "R_1_1"
        (pin passive line (at 0 3.81 270) (length 1.27)
          (name "~" (effects (font (size 1.27 1.27))))
          (number "1" (effects (font (size 1.27 1.27))))
        )
        (pin passive line (at 0 -3.81 90) (length 1.27)
          (name "~" (effects (font (size 1.27 1.27))))
          (number "2" (effects (font (size 1.27 1.27))))
        )
      )
      (embedded_fonts no)
    )"""


def _write_hierarchical_project(tmp_path: Path) -> tuple[Path, Path]:
    (tmp_path / "proj.kicad_pro").write_text(
        '{"meta": {"filename": "proj.kicad_pro"}}', encoding="utf-8"
    )

    root_uuid = "11111111-1111-4111-8111-111111111111"
    sheet_uuid = "22222222-2222-4222-8222-222222222222"
    sub_uuid = "33333333-3333-4333-8333-333333333333"

    root_sch = tmp_path / "proj.kicad_sch"
    sub_sch = tmp_path / "sub.kicad_sch"

    root_sch.write_text(
        f"""(kicad_sch
  (version 20250114)
  (generator "eeschema")
  (generator_version "9.0")
  (uuid "{root_uuid}")
  (paper "A4")
  (lib_symbols
    {_POWER_1V8_LIB}
  )
  (symbol (lib_id "power:+1V8") (at 50.8 50.8 0) (unit 1)
    (exclude_from_sim no) (in_bom yes) (on_board yes)
    (uuid "aaaa0001-0000-4000-8000-000000000001")
    (property "Reference" "#PWR01" (at 50.8 54.61 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (property "Value" "+1V8" (at 50.8 47.244 0) (effects (font (size 1.27 1.27))))
    (property "Footprint" "" (at 50.8 50.8 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (property "Datasheet" "" (at 50.8 50.8 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (pin "1" (uuid "aaaa0002-0000-4000-8000-000000000002"))
    (instances
      (project "proj"
        (path "/{root_uuid}" (reference "#PWR01") (unit 1))
      )
    )
  )
  (sheet (at 76.2 50.8) (size 25.4 25.4)
    (uuid "{sheet_uuid}")
    (property "Sheetname" "sub" (at 76.2 50.0 0) (effects (font (size 1.27 1.27))))
    (property "Sheetfile" "sub.kicad_sch" (at 76.2 77.0 0) (effects (font (size 1.27 1.27))))
  )
  (sheet_instances
    (path "/" (page "1"))
    (path "/{sheet_uuid}" (page "2"))
  )
)
""",
        encoding="utf-8",
    )

    sub_sch.write_text(
        f"""(kicad_sch
  (version 20250114)
  (generator "eeschema")
  (generator_version "9.0")
  (uuid "{sub_uuid}")
  (paper "A4")
  (lib_symbols
    {_RESISTOR_LIB}
  )
  (symbol (lib_id "Device:R") (at 101.6 101.6 0) (unit 1)
    (exclude_from_sim no) (in_bom yes) (on_board yes)
    (uuid "bbbb0001-0000-4000-8000-000000000001")
    (property "Reference" "R99" (at 103.632 101.6 90) (effects (font (size 1.27 1.27))))
    (property "Value" "10k" (at 101.6 101.6 90) (effects (font (size 1.27 1.27))))
    (property "Footprint" "" (at 99.822 101.6 90) (effects (font (size 1.27 1.27)) (hide yes)))
    (property "Datasheet" "" (at 101.6 101.6 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (pin "1" (uuid "bbbb0002-0000-4000-8000-000000000002"))
    (pin "2" (uuid "bbbb0003-0000-4000-8000-000000000003"))
    (instances
      (project "proj"
        (path "/{root_uuid}/{sheet_uuid}" (reference "R99") (unit 1))
      )
    )
  )
)
""",
        encoding="utf-8",
    )
    return root_sch, sub_sch


def test_connect_to_net_places_power_symbol_on_subsheet_for_project_power_net(
    tmp_path: Path,
) -> None:
    _, sub_sch = _write_hierarchical_project(tmp_path)

    result = ConnectionManager.connect_to_net(sub_sch, "R99", "1", "+1V8")
    assert result["success"] is True
    assert result["power_symbol"] == {"lib_id": "power:+1V8", "reference": "#PWR02"}

    sub_text = sub_sch.read_text(encoding="utf-8")
    assert '(symbol "power:+1V8"' in sub_text
    assert '(lib_id "power:+1V8") (at 101.6 95.25 0)' in sub_text
    assert '(reference "#PWR02")' in sub_text
    assert '(label "+1V8"' not in sub_text

    # Regular non-power signal still uses a net label.
    sig_result = ConnectionManager.connect_to_net(sub_sch, "R99", "2", "SIG_LOCAL")
    assert sig_result["success"] is True
    assert "power_symbol" not in sig_result
    sub_text_after = sub_sch.read_text(encoding="utf-8")
    assert '(label "SIG_LOCAL"' in sub_text_after
