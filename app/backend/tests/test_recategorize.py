from types import SimpleNamespace as NS

from kilo import recategorize


def test_suggests_a_category_from_the_description():
    mcu = NS(category="MSC", fields={"Description": "STMicroelectronics Arm Cortex-M33 MCU, 4096KB flash, LQFP144"})
    assert recategorize.suggest(mcu) == "MCU"
    assert recategorize.suggest(NS(category="MCU", fields=mcu.fields)) is None   # already there
    assert recategorize.suggest(NS(category="MSC", fields={"Description": "thing"})) is None


def test_connecting_kicad_to_another_library_uses_its_path_variable(tmp_path):
    """Switching libraries connects KiCad from the old process: the new library's ${X_LIB_DIR} must be used."""
    from kilo import kicad_setup
    lib = tmp_path / "demo"
    (lib / "symbols").mkdir(parents=True)
    (lib / "symbols" / "DEMO_Resistors.kicad_sym").write_text("(kicad_symbol_lib)", encoding="utf-8")
    (lib / "kpl.yaml").write_text("library:\n  name: DEMO\n  env_var: DEMO_LIB_DIR\n", encoding="utf-8")
    cfg = tmp_path / "kicad"
    cfg.mkdir()
    kicad_setup.connect(cfg, kpl_only=None, lib_root=lib)
    import json
    assert json.loads((cfg / "kicad_common.json").read_text())["environment"]["vars"]["DEMO_LIB_DIR"] == str(lib.resolve()).replace("\\", "/")
    assert "${DEMO_LIB_DIR}/symbols/DEMO_Resistors.kicad_sym" in (cfg / "sym-lib-table").read_text()
