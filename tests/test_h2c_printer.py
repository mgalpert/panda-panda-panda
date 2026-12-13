"""Printer profile tests: Bambu Lab H2C (H2D chassis with the Vortek hotend changer on the right nozzle)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for extra in (REPO_ROOT / "scripts", Path(__file__).resolve().parent):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import bambu_3mf_pack  # noqa: E402
import bambu_cad_preview  # noqa: E402
import bambu_preflight  # noqa: E402
import bambu_printers  # noqa: E402
from test_h2d_printer import _h2d_raw_status, _manifest, _plate_meta, _project  # noqa: E402

LEFT, RIGHT = 1, 2  # Bambu Studio extruder ids, same layout as the H2D


@pytest.fixture(autouse=True)
def _no_printer_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(bambu_printers.PRINTER_ENV_VAR, raising=False)


def _h2c_raw_status(types: Optional[Dict[int, str]] = None) -> Dict[str, Any]:
    """Unit A feeds the right (Vortek) nozzle, unit B the left. `types` overrides tray_type per global slot."""
    raw = _h2d_raw_status(model="O1C2")
    for slot, kind in (types or {}).items():
        unit, tray = divmod(slot - 1, 4)
        raw["ams"]["ams"]["ams"][unit]["tray"][tray]["tray_type"] = kind
    return raw


def _template() -> Dict[str, Any]:
    return json.loads(bambu_printers.template_path(bambu_printers.get_printer("h2c")).read_text(encoding="utf-8"))


# --- registry ---


def test_h2c_registry_lookup_reach_and_hotend_rack() -> None:
    h2c = bambu_printers.get_printer("h2c")
    assert bambu_printers.get_printer("O1C2") is h2c
    assert bambu_printers.get_printer("Bambu Lab H2C") is h2c
    assert bambu_printers.printer_from_model("Bambu Lab H2C 0.4 nozzle") is h2c
    assert bambu_printers.printer_from_model("O1D") is bambu_printers.get_printer("h2d")  # H2D detection unchanged
    assert h2c.is_multi_nozzle and h2c.bed_mm == (330.0, 320.0, 325.0)

    # The Vortek rack takes 20 mm off the right edge of the H2D plate; the left nozzle is unchanged.
    assert bambu_printers.reach(h2c, [LEFT]) == {"x_min": 0.0, "x_max": 325.0, "y_min": 0.0, "y_max": 320.0, "z_max": 320.0}
    assert bambu_printers.reach(h2c, [RIGHT]) == {"x_min": 25.0, "x_max": 330.0, "y_min": 0.0, "y_max": 320.0, "z_max": 325.0}
    both = bambu_printers.reach(h2c)
    assert (both["x_min"], both["x_max"], both["z_max"]) == (25.0, 325.0, 320.0)  # 300 mm shared width

    left, right = bambu_printers.nozzle_for(h2c, "L"), bambu_printers.nozzle_for(h2c, "right")
    assert (left.hotend_slots, right.hotend_slots) == (1, 6)
    assert (left.device_id, right.device_id) == (1, 0)
    assert bambu_printers.unprintable_on(left, "TPU") and bambu_printers.unprintable_on(left, "tpu-ams")
    assert not bambu_printers.unprintable_on(right, "TPU")
    assert bambu_printers.unprintable_on(right, "PPA-CF") and not bambu_printers.unprintable_on(left, "PPA-CF")
    assert not bambu_printers.unprintable_on(left, "PLA") and not bambu_printers.unprintable_on(left, "")

    described = bambu_printers.describe(h2c)
    assert [n["hotend_slots"] for n in described["nozzles"]] == [1, 6]
    assert described["presets"] == sorted(bambu_printers.PRINTERS["h2c"].presets)


def test_h2c_preset_translation_between_printers() -> None:
    h2c = bambu_printers.get_printer("h2c")
    assert bambu_printers.translate_preset("0.08mm High Quality @BBL P2S", h2c) == "0.08mm High Quality @BBL H2C"
    assert bambu_printers.translate_preset("0.08mm Extra Fine @BBL H2D", h2c) == "0.08mm High Quality @BBL H2C"
    assert bambu_printers.translate_preset("0.20mm Balanced Strength @BBL H2D", h2c) == "0.20mm Standard @BBL H2C"
    assert bambu_printers.translate_preset("0.28mm Extra Draft @BBL P2S", h2c) is None
    assert bambu_printers.translate_preset("0.16mm High Quality @BBL H2C", bambu_printers.get_printer("p2s")) == (
        "0.16mm High Quality @BBL P2S"
    )


# --- template ---


def test_h2c_template_matches_the_official_presets() -> None:
    tpl = _template()
    h2d = json.loads((REPO_ROOT / "data" / "bambu_h2d_project_settings_template.json").read_text(encoding="utf-8"))
    assert set(tpl) == set(h2d)  # same key set Bambu Studio writes for the H2 family
    assert tpl["printer_model"] == "Bambu Lab H2C"
    assert tpl["printer_settings_id"] == "Bambu Lab H2C 0.4 nozzle"
    assert tpl["print_settings_id"] == tpl["inherits"] == "0.20mm Standard @BBL H2C"
    assert tpl["printable_area"] == ["0x0", "330x0", "330x320", "0x320"]
    assert tpl["extruder_printable_area"] == ["0x0,325x0,325x320,0x320", "25x0,330x0,330x320,25x320"]
    assert tpl["extruder_printable_height"] == ["320", "325"]
    assert tpl["extruder_max_nozzle_count"] == ["1", "6"]
    # One hotend per nozzle declared: Bambu Studio fills in the real Vortek rack from the connected printer.
    assert tpl["extruder_nozzle_count"] == ["1", "1"]
    assert len(tpl["filament_colour"]) == 8
    assert tpl["filament_settings_id"] == ["Bambu PLA Basic @BBL H2C"] * 8
    assert "machine: H2C" in tpl["machine_start_gcode"]
    assert len(tpl["printer_extruder_id"]) == len(tpl["printer_extruder_variant"]) == len(tpl["retraction_length"])
    h2c = bambu_printers.get_printer("h2c")
    volumes = bambu_3mf_pack.project_nozzle_volumes(tpl, h2c)
    assert tpl["flush_volumes_matrix"] == bambu_3mf_pack.build_flush_matrix(tpl["filament_colour"], volumes)

    overrides = tpl[bambu_printers.PRESET_OVERRIDES_KEY]
    assert set(overrides) == h2c.presets - {"0.20mm Standard @BBL H2C"}
    assert overrides["0.08mm High Quality @BBL H2C"]["layer_height"] == "0.08"


# --- packing and audit ---


def test_h2c_pack_defaults_and_audit(tmp_path: Path) -> None:
    out = tmp_path / "h2c.3mf"
    res = bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1]), out, printer="h2c", mode="hueforge")
    assert res["printer"] == "h2c" and res["preset"] == "0.08mm High Quality @BBL H2C"
    proj = _project(out)
    assert bambu_printers.PRESET_OVERRIDES_KEY not in proj
    assert proj["printer_model"] == "Bambu Lab H2C" and proj["layer_height"] == "0.08"
    assert proj["flush_multiplier"] == ["0.80", "0.80"]

    audit = bambu_3mf_pack.audit_3mf(out)
    assert audit["verdict"] == "PROCEED", audit["errors"]
    assert audit["printer"] == "h2c"
    assert (audit["objects"][0]["x_min"], audit["objects"][0]["x_max"]) == (79.0, 119.0)  # centered at X 99
    assert 200.0 < audit["prime_tower_bbox"]["x_min"] and audit["prime_tower_bbox"]["x_max"] <= 330.0


def test_h2c_pack_pins_nozzles_from_live_ams(tmp_path: Path) -> None:
    status = bambu_preflight.normalize_printer_status(_h2c_raw_status())
    assert status["printer"]["profile"] == "h2c"
    assert {s["slot"]: s["nozzle"] for s in status["ams_slots"]}[1] == "right"

    out = tmp_path / "live.3mf"
    res = bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1, 5]), out, ams_status=status, printer="h2c")
    assert res["filament_nozzles"] == {"1": "right", "5": "left"}
    assert _plate_meta(out)["filament_maps"] == "2 2 2 2 1 1 1 1"
    audit = bambu_3mf_pack.audit_3mf(out)
    assert audit["verdict"] == "PROCEED", audit["errors"]
    assert audit["nozzles_used"] == ["left", "right"]


def test_h2c_pack_refuses_materials_a_nozzle_cannot_print(tmp_path: Path) -> None:
    # TPU on unit B (left nozzle) is refused; the same spool on unit A (right, Vortek) is fine.
    on_left = bambu_preflight.normalize_printer_status(_h2c_raw_status({5: "TPU-AMS"}))
    with pytest.raises(ValueError, match=r"filament 5 \(TPU-AMS\) on the left nozzle"):
        bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1, 5]), tmp_path / "a.3mf", printer="h2c", ams_status=on_left)
    on_right = bambu_preflight.normalize_printer_status(_h2c_raw_status({1: "TPU-AMS"}))
    res = bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1, 5]), tmp_path / "b.3mf", printer="h2c", ams_status=on_right)
    assert res["filament_nozzles"] == {"1": "right", "5": "left"}

    # PPA-CF cannot go through the Vortek hotends.
    with pytest.raises(ValueError, match="right nozzle"):
        bambu_3mf_pack.pack_from_manifest(
            _manifest(tmp_path, [1]), tmp_path / "c.3mf", printer="h2c", filament_nozzles="1:R", material="ppa-cf"
        )
    # The H2D has no such limits.
    bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1]), tmp_path / "d.3mf", printer="h2d", filament_nozzles="1:L", material="tpu")


def test_h2c_audit_enforces_the_narrower_right_reach(tmp_path: Path) -> None:
    def audit(center: tuple, nozzles: str, extruders: tuple = (1,), size: tuple = (30.0, 30.0, 4.0)) -> Dict[str, Any]:
        out = tmp_path / "plate.3mf"
        manifest = _manifest(tmp_path, list(extruders), size=size, center=center)
        bambu_3mf_pack.pack_from_manifest(manifest, out, printer="h2c", filament_nozzles=nozzles)
        return bambu_3mf_pack.audit_3mf(out)

    # X 320-350 is fine for the H2D right nozzle but runs off the 330 mm H2C plate.
    off = audit((335.0, 100.0), "1:R")
    assert any("exceeds 330x320 bed bounds" in e for e in off["errors"]), off["errors"]
    # X 300-330: right nozzle only; the left nozzle stops at 325.
    assert audit((315.0, 100.0), "1:R")["verdict"] == "PROCEED"
    left = audit((315.0, 100.0), "1:L")
    assert any("move it at least 5.0mm in -X" in e for e in left["errors"]), left["errors"]
    # X 0-30: left nozzle only, as on the H2D.
    assert audit((15.0, 100.0), "1:L")["verdict"] == "PROCEED"
    assert any("(X 25-330mm)" in e for e in audit((15.0, 100.0), "1:R")["errors"])
    # A plate on both nozzles must stay inside X 25-325.
    both = audit((315.0, 40.0), "1:R,5:L", extruders=(1, 5))
    assert both["verdict"] == "BLOCKED"
    assert any("left+right nozzle(s) can reach (X 25-325mm)" in e for e in both["errors"]), both["errors"]


def test_h2c_cad_preview_uses_the_h2c_build_volume(tmp_path: Path) -> None:
    from test_h2d_printer import _box_stl

    def inspect(size: tuple, printer: str) -> Dict[str, Any]:
        stl = _box_stl(tmp_path / "block.stl", *size)
        return bambu_cad_preview.inspect_cad(
            stl, render_png=False, receipt_path=tmp_path / "r.json", profile="simple-block", printer=printer
        )

    def rules(result: Dict[str, Any]) -> List[tuple]:
        return [(f["rule"], f["severity"]) for f in result["findings"] if f["rule"] == "build_volume"]

    h2c = inspect((300.0, 60.0, 10.0), "h2c")
    assert h2c["printer"] == "h2c" and rules(h2c) == []
    assert h2c["all_nozzle_reach_mm"] == [300.0, 320.0, 320.0]
    # 310 mm wide: past the shared 300 mm, still inside the left nozzle's 325 mm.
    assert rules(inspect((310.0, 310.0, 10.0), "h2c")) == [("build_volume", "warn")]
    # 330 x 321 mm prints nowhere on the H2C.
    assert rules(inspect((330.0, 321.0, 10.0), "h2c")) == [("build_volume", "fail")]


# --- Bambu Studio nozzle slots (verified against the Bambu Studio 2.9.2.62 CLI) ---


@pytest.mark.parametrize("key", ["h2d", "h2c"])
def test_dual_nozzle_templates_declare_consistent_nozzle_slots(key: str) -> None:
    # With extruder_nozzle_slot empty, Bambu Studio 2.9 refuses to slice: "No valid nozzle found".
    tpl = json.loads(bambu_printers.template_path(bambu_printers.get_printer(key)).read_text(encoding="utf-8"))
    total = sum(int(c) for c in tpl["extruder_nozzle_count"])
    assert total == len(tpl["extruder_nozzle_slot"]) == len(tpl["extruder_nozzle_diameter"]) == len(tpl["extruder_nozzle_volume_type"])
    assert tpl["extruder_nozzle_slot"] == ["0", "1"]


def test_extruder_nozzle_slots_count_across_racks() -> None:
    assert bambu_printers.extruder_nozzle_slots(["1", "1"]) == ["0", "1"]
    assert bambu_printers.extruder_nozzle_slots(["1", "6"]) == ["0", "1"]
    assert bambu_printers.extruder_nozzle_slots([6, 1]) == ["0", "6"]


def test_h2c_pack_declares_the_vortek_rack(tmp_path: Path) -> None:
    out = tmp_path / "rack.3mf"
    res = bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1, 2, 3, 4]), out, printer="h2c", filament_nozzles="R,R,R,R", hotends=4)
    assert res["hotends"] == {"left": 1, "right": 4}
    proj = _project(out)
    assert proj["extruder_nozzle_count"] == ["1", "4"]
    assert proj["extruder_nozzle_slot"] == ["0", "1", "2", "3", "4"]
    assert proj["extruder_nozzle_diameter"] == ["0.4"] * 5 and proj["extruder_nozzle_volume_type"] == ["Standard"] * 5
    assert bambu_3mf_pack.audit_3mf(out)["verdict"] == "PROCEED"

    # Manifest key works too; default leaves the template's one hotend per nozzle.
    res = bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1], hotends=6), tmp_path / "m.3mf", printer="h2c")
    assert res["hotends"] == {"left": 1, "right": 6}
    res = bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1]), tmp_path / "d.3mf", printer="h2c")
    assert res["hotends"] == {} and _project(tmp_path / "d.3mf")["extruder_nozzle_count"] == ["1", "1"]

    with pytest.raises(ValueError, match="holds 1-6 hotends, not 7"):
        bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1]), tmp_path / "x.3mf", printer="h2c", hotends=7)
    with pytest.raises(ValueError, match="has fixed hotends"):
        bambu_3mf_pack.pack_from_manifest(_manifest(tmp_path, [1]), tmp_path / "y.3mf", printer="h2d", hotends=2)
