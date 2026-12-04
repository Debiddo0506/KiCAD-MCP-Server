import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from skip import Schematic
except ImportError:
    # kicad-skip is optional; fall back to Any so these type hints stay valid.
    Schematic = Any

logger = logging.getLogger(__name__)

# Import new wire and pin managers
try:
    from commands.pin_locator import PinLocator
    from commands.wire_manager import WireManager

    WIRE_MANAGER_AVAILABLE = True
except ImportError:
    logger.warning("WireManager/PinLocator not available")
    WIRE_MANAGER_AVAILABLE = False


class ConnectionManager:
    """Manage connections between components in schematics"""

    # Initialize pin locator (class variable, shared across instances)
    _pin_locator = None

    @classmethod
    def get_pin_locator(cls) -> Any:
        """Get or create pin locator instance"""
        if cls._pin_locator is None and WIRE_MANAGER_AVAILABLE:
            cls._pin_locator = PinLocator()
        return cls._pin_locator

    @staticmethod
    def add_net_label(schematic: Schematic, net_name: str, position: list) -> Any:
        """
        Add a net label to the schematic

        Args:
            schematic: Schematic object
            net_name: Name of the net (e.g., "VCC", "GND", "SIGNAL_1")
            position: [x, y] coordinates for the label

        Returns:
            Label object or None on error
        """
        try:
            if not hasattr(schematic, "label"):
                logger.error("Schematic does not have label collection")
                return None

            label = schematic.label.append(text=net_name, at={"x": position[0], "y": position[1]})
            logger.info(f"Added net label '{net_name}' at {position}")
            return label
        except Exception as e:
            logger.error(f"Error adding net label: {e}")
            return None

    @staticmethod
    def _extract_lib_symbol_block(text: str, lib_id: str) -> Optional[str]:
        """Return raw `(symbol "<lib_id>" ...)` block from `text`'s `lib_symbols`, if present."""
        import sexpdata
        from utils.sexpr_format import iter_child_offsets, match_paren, unescape_sexpr_string

        for offset in iter_child_offsets(text):
            if not text.startswith("(lib_symbols", offset):
                continue
            end = match_paren(text, offset)
            if end == -1:
                return None
            lib_block = text[offset : end + 1]
            for child in iter_child_offsets(lib_block):
                if not lib_block.startswith("(symbol", child):
                    continue
                cend = match_paren(lib_block, child)
                if cend == -1:
                    continue
                sym_block = lib_block[child : cend + 1]
                # Inspect the symbol name token right after "(symbol "
                try:
                    header_end = sym_block.find("\n")
                    head_line = sym_block[:header_end] if header_end != -1 else sym_block
                    if f'"{lib_id}"' in head_line:
                        return sym_block
                    parsed = sexpdata.loads(sym_block)
                    if (
                        isinstance(parsed, list)
                        and len(parsed) > 1
                        and unescape_sexpr_string(str(parsed[1])) == lib_id
                    ):
                        return sym_block
                except Exception:
                    continue
            return None
        return None

    @staticmethod
    def _find_project_power_symbol(
        schematic_path: Path, net_name: str
    ) -> Optional[tuple[str, Optional[str]]]:
        """Return `(lib_id, lib_def_block)` if *net_name* matches a power symbol in the project."""
        if not schematic_path.is_file():
            return None
        try:
            import re
            from utils.file_io import read_text_preserve_newline
            from utils.sexpr_format import (
                QUOTED_VALUE,
                iter_child_offsets,
                match_paren,
                unescape_sexpr_string,
            )
            from utils.sheet_tree import instance_paths, sheet_tree
            from utils.symbol_instances import power_lib_ids
        except Exception as exc:
            logger.debug("Power symbol scan helpers unavailable: %s", exc)
            return None

        root, _paths = instance_paths(schematic_path)
        sheets: List[Path] = sheet_tree(root) if root is not None else []
        resolved = {str(p.resolve()) for p in sheets}
        if str(schematic_path.resolve()) not in resolved:
            sheets.append(schematic_path)

        lib_id_re = re.compile(rf"\(lib_id\s+{QUOTED_VALUE}")
        value_re = re.compile(rf'\(property\s+"Value"\s+{QUOTED_VALUE}')

        matched_lib_id: Optional[str] = None
        sheet_texts: List[str] = []
        for sheet in sheets:
            if not sheet.is_file():
                continue
            try:
                text, _ = read_text_preserve_newline(sheet)
            except (OSError, UnicodeDecodeError):
                continue
            sheet_texts.append(text)
            pwr_ids = power_lib_ids(text)
            for offset in iter_child_offsets(text):
                if not text.startswith("(symbol", offset):
                    continue
                end = match_paren(text, offset)
                if end == -1:
                    continue
                block = text[offset : end + 1]
                m_lib = lib_id_re.search(block)
                if not m_lib:
                    continue  # lib_symbols entry or non-placed symbol
                lib_id = unescape_sexpr_string(m_lib.group(1))
                if not (lib_id.lower().startswith("power:") or lib_id in pwr_ids):
                    continue
                m_val = value_re.search(block)
                val = unescape_sexpr_string(m_val.group(1)) if m_val else ""
                if val == net_name:
                    matched_lib_id = lib_id
                    break
            if matched_lib_id is not None:
                break

        if matched_lib_id is None:
            return None

        lib_def_block: Optional[str] = None
        for text in sheet_texts:
            lib_def_block = ConnectionManager._extract_lib_symbol_block(text, matched_lib_id)
            if lib_def_block is not None:
                break
        return matched_lib_id, lib_def_block

    @staticmethod
    def _ensure_power_lib_symbol(
        schematic_path: Path, lib_id: str, lib_def_block: Optional[str]
    ) -> Optional[str]:
        """Ensure `(symbol "<lib_id>" ...)` is present in `schematic_path`'s `lib_symbols`."""
        from utils.file_io import read_text_preserve_newline, write_text_atomic
        from utils.sexpr_format import match_paren

        existing_block = None
        content, newline = read_text_preserve_newline(schematic_path)
        existing_block = ConnectionManager._extract_lib_symbol_block(content, lib_id)
        if existing_block is not None:
            return existing_block

        if lib_def_block is not None:
            indented_lines = [
                ("    " + line if line.strip() else line) for line in lib_def_block.split("\n")
            ]
            indented_block = "\n".join(indented_lines)
            lib_sym_start = content.find("(lib_symbols")
            if lib_sym_start != -1:
                lib_sym_end = match_paren(content, lib_sym_start)
                if lib_sym_end != -1:
                    updated = (
                        content[:lib_sym_end]
                        + "\n    "
                        + indented_block
                        + "\n  "
                        + content[lib_sym_end:]
                    )
                    write_text_atomic(schematic_path, updated, newline)
                    return lib_def_block

        from commands.dynamic_symbol_loader import DynamicSymbolLoader

        library_name, symbol_name = lib_id.split(":", 1) if ":" in lib_id else ("power", lib_id)
        loader = DynamicSymbolLoader()
        loader.inject_symbol_into_schematic(schematic_path, library_name, symbol_name)
        new_content, _ = read_text_preserve_newline(schematic_path)
        return ConnectionManager._extract_lib_symbol_block(new_content, lib_id)

    @staticmethod
    def connect_to_net(
        schematic_path: Path, component_ref: str, pin_name: str, net_name: str
    ) -> Dict[str, Any]:
        """
        Connect a component pin to a named net using a wire stub and label
        (or a matching project power symbol when the net is named by power symbols).

        Args:
            schematic_path: Path to .kicad_sch file
            component_ref: Reference designator (e.g., "U1", "U1_")
            pin_name: Pin name/number
            net_name: Name of the net to connect to (e.g., "VCC", "GND", "SIGNAL_1")

        Returns:
            Dict with keys:
              success        – bool
              pin_location   – [x, y] exact pin endpoint used (present on success)
              label_location – [x, y] where the net label / power symbol was placed
              wire_stub      – [[x1,y1],[x2,y2]] the wire segment added (present on success)
              message        – human-readable status
        """
        try:
            if not WIRE_MANAGER_AVAILABLE:
                logger.error("WireManager/PinLocator not available")
                return {"success": False, "message": "WireManager/PinLocator not available"}

            locator = ConnectionManager.get_pin_locator()
            if not locator:
                logger.error("Pin locator unavailable")
                return {"success": False, "message": "Pin locator unavailable"}

            # Get pin location using PinLocator
            pin_loc = locator.get_pin_location(schematic_path, component_ref, pin_name)
            if not pin_loc:
                msg = f"Could not locate pin {component_ref}/{pin_name}"
                logger.error(msg)
                return {"success": False, "message": msg}

            # Add a small wire stub from the pin (2.54mm = 0.1 inch, standard grid spacing)
            # Stub direction follows the pin's outward angle from the PinLocator
            try:
                pin_angle_deg = locator.get_pin_angle(schematic_path, component_ref, pin_name) or 0
            except Exception as e:
                logger.warning(
                    f"Could not get pin angle for {component_ref}/{pin_name}, defaulting to 0: {e}"
                )
                pin_angle_deg = 0
            import math as _math

            angle_rad = _math.radians(pin_angle_deg)
            stub_end = [
                round(pin_loc[0] + 2.54 * _math.cos(angle_rad), 4),
                round(pin_loc[1] - 2.54 * _math.sin(angle_rad), 4),
            ]

            # Create wire stub using WireManager
            wire_success = WireManager.add_wire(schematic_path, pin_loc, stub_end)
            if not wire_success:
                msg = "Failed to create wire stub for net connection"
                logger.error(msg)
                return {"success": False, "message": msg}

            # If the project already names this net via a power symbol (e.g. power:+1V8,
            # power:GND), place that power symbol at the stub end rather than a local label
            # so sub-sheet pins join the global power net instead of a sheet-local net (#634).
            power_match = ConnectionManager._find_project_power_symbol(schematic_path, net_name)
            if power_match is not None:
                import sexpdata
                from commands.dynamic_symbol_loader import DynamicSymbolLoader
                from utils.power_reference import allocate_power_reference

                lib_id, lib_def_block = power_match
                library_name, symbol_name = (
                    lib_id.split(":", 1) if ":" in lib_id else ("power", lib_id)
                )
                ensured_def = ConnectionManager._ensure_power_lib_symbol(
                    schematic_path, lib_id, lib_def_block
                )
                pin_dx, pin_dy = 0.0, 0.0
                if ensured_def:
                    try:
                        lib_pins = WireManager._parse_lib_pins(sexpdata.loads(ensured_def), unit=1)
                        if lib_pins:
                            pin_dx, pin_dy = lib_pins[0]
                    except Exception:
                        pass

                sym_x = round(stub_end[0] - pin_dx, 4)
                sym_y = round(stub_end[1] + pin_dy, 4)
                ref = allocate_power_reference(schematic_path, "#PWR") or "#PWR?"
                loader = DynamicSymbolLoader()
                placed = loader.create_component_instance(
                    schematic_path,
                    library_name,
                    symbol_name,
                    reference=ref,
                    value=net_name,
                    x=sym_x,
                    y=sym_y,
                )
                if not placed:
                    msg = f"Failed to place power symbol '{lib_id}' for net '{net_name}'"
                    logger.error(msg)
                    return {"success": False, "message": msg}

                # create_component_instance snaps origin to the 1.27mm schematic grid;
                # add a short bridge segment if stub_end was off-grid so endpoints meet.
                snapped_x = round(round(sym_x / 1.27) * 1.27, 2)
                snapped_y = round(round(sym_y / 1.27) * 1.27, 2)
                actual_pin = [round(snapped_x + pin_dx, 4), round(snapped_y - pin_dy, 4)]
                if (
                    abs(actual_pin[0] - stub_end[0]) > 1e-4
                    or abs(actual_pin[1] - stub_end[1]) > 1e-4
                ):
                    WireManager.add_wire(schematic_path, stub_end, actual_pin)

                logger.info(
                    f"Connected {component_ref}/{pin_name} to power net '{net_name}' ({lib_id} {ref})"
                )
                return {
                    "success": True,
                    "message": f"Connected {component_ref}/{pin_name} to power net '{net_name}' ({lib_id} {ref})",
                    "pin_location": pin_loc,
                    "label_location": actual_pin,
                    "wire_stub": [pin_loc, stub_end],
                    "power_symbol": {"lib_id": lib_id, "reference": ref},
                }

            # Add label at the end of the stub using WireManager
            label_success = WireManager.add_label(
                schematic_path, net_name, stub_end, label_type="label"
            )
            if not label_success:
                msg = f"Failed to add net label '{net_name}'"
                logger.error(msg)
                return {"success": False, "message": msg}

            logger.info(f"Connected {component_ref}/{pin_name} to net '{net_name}'")
            return {
                "success": True,
                "message": f"Connected {component_ref}/{pin_name} to net '{net_name}'",
                "pin_location": pin_loc,
                "label_location": stub_end,
                "wire_stub": [pin_loc, stub_end],
            }

        except Exception as e:
            logger.error(f"Error connecting to net: {e}")
            import traceback

            logger.error(traceback.format_exc())
            return {"success": False, "message": str(e)}

    @staticmethod
    def connect_passthrough(
        schematic_path: Path,
        source_ref: str,
        target_ref: str,
        net_prefix: str = "PIN",
        pin_offset: int = 0,
    ) -> Dict[str, List[str]]:
        """
        Connect all pins of source_ref to matching pins of target_ref via shared net labels.
        Useful for passthrough adapters: J1 pin N <-> J2 pin N on net {net_prefix}_{N}.

        Args:
            schematic_path: Path to .kicad_sch file
            source_ref: Reference of the first connector (e.g., "J1")
            target_ref: Reference of the second connector (e.g., "J2")
            net_prefix: Prefix for generated net names (default: "PIN" -> PIN_1, PIN_2, ...)
            pin_offset: Add this value to the pin number when building the net name (default 0)

        Returns:
            dict with 'connected' list and 'failed' list
        """
        if not WIRE_MANAGER_AVAILABLE:
            logger.error("WireManager/PinLocator not available")
            return {"connected": [], "failed": ["WireManager unavailable"]}

        locator = ConnectionManager.get_pin_locator()
        if not locator:
            return {"connected": [], "failed": ["PinLocator unavailable"]}

        # Get all pins of source and target
        src_pins = locator.get_all_symbol_pins(schematic_path, source_ref) or {}
        tgt_pins = locator.get_all_symbol_pins(schematic_path, target_ref) or {}

        if not src_pins:
            return {"connected": [], "failed": [f"No pins found on {source_ref}"]}
        if not tgt_pins:
            return {"connected": [], "failed": [f"No pins found on {target_ref}"]}

        connected = []
        failed = []

        for pin_num in sorted(src_pins.keys(), key=lambda x: int(x) if x.isdigit() else 0):
            try:
                net_name = (
                    f"{net_prefix}_{int(pin_num) + pin_offset}"
                    if pin_num.isdigit()
                    else f"{net_prefix}_{pin_num}"
                )

                res_src = ConnectionManager.connect_to_net(
                    schematic_path, source_ref, pin_num, net_name
                )
                if not res_src.get("success"):
                    failed.append(f"{source_ref}/{pin_num}")
                    continue

                if pin_num in tgt_pins:
                    res_tgt = ConnectionManager.connect_to_net(
                        schematic_path, target_ref, pin_num, net_name
                    )
                    if not res_tgt.get("success"):
                        failed.append(f"{target_ref}/{pin_num}")
                        continue
                else:
                    failed.append(f"{target_ref}/{pin_num} (pin not found)")
                    continue

                connected.append(f"{source_ref}/{pin_num} <-> {target_ref}/{pin_num} [{net_name}]")
            except Exception as e:
                failed.append(f"{source_ref}/{pin_num}: {e}")

        logger.info(f"connect_passthrough: {len(connected)} connected, {len(failed)} failed")
        return {"connected": connected, "failed": failed}

    @staticmethod
    def get_net_connections(
        schematic: Schematic, net_name: str, schematic_path: Optional[Path] = None
    ) -> List[Dict]:
        """
        Get all connections for a named net using wire graph analysis

        Args:
            schematic: Schematic object
            net_name: Name of the net to query
            schematic_path: Optional path to schematic file (enables accurate pin matching)

        Returns:
            List of connections: [{"component": ref, "pin": pin_name}, ...]
        """
        try:
            from commands.pin_locator import PinLocator

            connections = []
            tolerance = 0.5  # 0.5mm tolerance for point coincidence (grid spacing consideration)

            def points_coincide(p1: Any, p2: Any) -> bool:
                """Check if two points are the same (within tolerance)"""
                if not p1 or not p2:
                    return False
                dx = abs(p1[0] - p2[0])
                dy = abs(p1[1] - p2[1])
                return dx < tolerance and dy < tolerance

            # 1. Find all labels with this net name
            if not hasattr(schematic, "label"):
                logger.warning("Schematic has no labels")
                return connections

            net_label_positions = []
            for label in schematic.label:
                if hasattr(label, "value") and label.value == net_name:
                    if hasattr(label, "at") and hasattr(label.at, "value"):
                        pos = label.at.value
                        net_label_positions.append([float(pos[0]), float(pos[1])])

            if not net_label_positions:
                logger.info(f"No labels found for net '{net_name}'")
                return connections

            logger.debug(f"Found {len(net_label_positions)} labels for net '{net_name}'")

            # 2. Find all wires connected to these label positions.
            # A missing wire attribute is fine — all_match_points will still
            # include label positions, so label-at-pin connections are detected.
            connected_wire_points: set[tuple[float, float]] = set()
            if not hasattr(schematic, "wire"):
                logger.debug("Schematic has no wires — will match labels to pins directly")

            for wire in (schematic.wire if hasattr(schematic, "wire") else []):
                if hasattr(wire, "pts") and hasattr(wire.pts, "xy"):
                    # Get all points in this wire (polyline)
                    wire_points = []
                    for point in wire.pts.xy:
                        if hasattr(point, "value"):
                            wire_points.append([float(point.value[0]), float(point.value[1])])

                    # Check if any wire point touches a label
                    wire_connected = False
                    for wire_pt in wire_points:
                        for label_pt in net_label_positions:
                            if points_coincide(wire_pt, label_pt):
                                wire_connected = True
                                break
                        if wire_connected:
                            break

                    # If this wire is connected to the net, add all its points
                    if wire_connected:
                        for pt in wire_points:
                            connected_wire_points.add((pt[0], pt[1]))

            # Build match points: union of wire endpoints AND label positions.
            # This handles the valid KiCad style where a net label is placed
            # directly at a pin endpoint with no wire segment in between.
            all_match_points = connected_wire_points | {(p[0], p[1]) for p in net_label_positions}

            if not all_match_points:
                logger.debug(f"No connection points found for net '{net_name}'")
                return connections

            logger.debug(
                f"Found {len(connected_wire_points)} wire points, "
                f"{len(net_label_positions)} direct label positions, "
                f"{len(all_match_points)} total match points for net '{net_name}'"
            )

            # 3. Find component pins at wire endpoints
            if not hasattr(schematic, "symbol"):
                logger.warning("Schematic has no symbols")
                return connections

            # Create pin locator for accurate pin matching (if schematic_path available)
            locator = None
            if schematic_path and WIRE_MANAGER_AVAILABLE:
                locator = PinLocator()

            for symbol in schematic.symbol:
                # Skip template symbols
                if not hasattr(symbol.property, "Reference"):
                    continue

                ref = symbol.property.Reference.value
                if ref.startswith("_TEMPLATE"):
                    continue

                # Get lib_id for pin location lookup
                lib_id = symbol.lib_id.value if hasattr(symbol, "lib_id") else None
                if not lib_id:
                    continue

                # If we have PinLocator and schematic_path, do accurate pin matching
                if locator and schematic_path:
                    try:
                        # Get all pins for this symbol
                        pins = locator.get_symbol_pins(schematic_path, lib_id)
                        if not pins:
                            continue

                        # Check each pin
                        for pin_num, pin_data in pins.items():
                            # Get pin location
                            pin_loc = locator.get_pin_location(schematic_path, ref, pin_num)
                            if not pin_loc:
                                continue

                            # Check if pin coincides with any match point
                            for wire_pt_tup in all_match_points:
                                if points_coincide(pin_loc, list(wire_pt_tup)):
                                    connections.append({"component": ref, "pin": pin_num})
                                    break  # Pin found, no need to check more wire points

                    except Exception as e:
                        logger.warning(f"Error matching pins for {ref}: {e}")
                        # Fall back to proximity matching
                        pass

                # Fallback: proximity-based matching if no PinLocator
                if not locator or not schematic_path:
                    symbol_pos = symbol.at.value if hasattr(symbol, "at") else None
                    if not symbol_pos:
                        continue

                    symbol_x = float(symbol_pos[0])
                    symbol_y = float(symbol_pos[1])

                    # Check if symbol is near any match point (within 10mm)
                    for wire_pt_tup in all_match_points:
                        dist = (
                            (symbol_x - wire_pt_tup[0]) ** 2 + (symbol_y - wire_pt_tup[1]) ** 2
                        ) ** 0.5
                        if dist < 10.0:  # 10mm proximity threshold
                            connections.append({"component": ref, "pin": "unknown"})
                            break  # Only add once per component

            logger.info(f"Found {len(connections)} connections for net '{net_name}'")
            return connections

        except Exception as e:
            logger.error(f"Error getting net connections: {e}")
            import traceback

            logger.error(traceback.format_exc())
            return []

    @staticmethod
    def generate_netlist(
        schematic: Schematic, schematic_path: Optional[Path] = None
    ) -> Dict[str, Any]:
        """
        Generate a netlist from the schematic

        Args:
            schematic: Schematic object
            schematic_path: Optional path to schematic file (enables accurate pin matching
                via PinLocator; without it, only one connection per component is found)

        Returns:
            Dictionary with net information:
            {
                "nets": [
                    {
                        "name": "VCC",
                        "connections": [
                            {"component": "R1", "pin": "1"},
                            {"component": "C1", "pin": "1"}
                        ]
                    },
                    ...
                ],
                "components": [
                    {"reference": "R1", "value": "10k", "footprint": "..."},
                    ...
                ]
            }
        """
        try:
            from commands.wire_connectivity import get_connections_for_nets

            netlist: Dict[str, Any] = {"nets": [], "components": []}

            # Gather all components
            if hasattr(schematic, "symbol"):
                for symbol in schematic.symbol:
                    component_info = {
                        "reference": symbol.property.Reference.value,
                        "value": (
                            symbol.property.Value.value if hasattr(symbol.property, "Value") else ""
                        ),
                        "footprint": (
                            symbol.property.Footprint.value
                            if hasattr(symbol.property, "Footprint")
                            else ""
                        ),
                    }
                    netlist["components"].append(component_info)

            # Gather all nets from labels and global labels
            net_names: set = set()
            for attr_name in ("label", "global_label"):
                if hasattr(schematic, attr_name):
                    for label in getattr(schematic, attr_name):
                        if hasattr(label, "value"):
                            net_names.add(label.value)

            sch_path_str = str(schematic_path) if schematic_path else ""
            # Batched: every sheet is parsed and pin-located once for the whole
            # net list, instead of once per net.
            connections_by_net = get_connections_for_nets(
                schematic, sch_path_str, sorted(net_names)
            )
            for net_name, connections in connections_by_net.items():
                if connections:
                    netlist["nets"].append({"name": net_name, "connections": connections})

            logger.info(
                f"Generated netlist with {len(netlist['nets'])} nets and {len(netlist['components'])} components"
            )
            return netlist

        except Exception as e:
            logger.error(f"Error generating netlist: {e}")
            return {"nets": [], "components": []}
