"""Parser check against saved BL-NET pages. Run: python3 tests/test_parse.py"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).parent
spec = importlib.util.spec_from_file_location(
    "api", ROOT.parent / "custom_components" / "ta_blnet" / "api.py")
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


def page(name):
    return (ROOT / "fixtures" / name).read_bytes().decode("latin-1")


def test_parse():
    inputs = api.parse_inputs(page("n1_580500.htm"))
    assert inputs[1] == {"name": "TKollektor1", "value": 4.2, "unit": "°C"}
    assert inputs[15] == {"name": "Durchfl.Sol.", "value": 0.0, "unit": "l/h"}
    assert 12 not in inputs and len(inputs) == 12

    out = api.parse_outputs(page("n1_580600.htm"))
    assert out[1] == {"name": "Pumpe-Solar1", "kind": "digital", "mode": "AUTO", "state": "AUS",
                      "value": None, "unit": None, "ctrl": "A12001"}
    assert out[10]["kind"] == "mixer" and out[10]["mode"] == "AUTO" and out[10]["state"] == "AUS"
    assert out[10]["ctrl"] == "A1200A" and 11 not in out
    assert out[16]["value"] == 1.49 and out[16]["unit"] == "V" and out[16]["mode"] == "AUTO"
    assert out[16]["kind"] == "analog"
    assert out[16]["ctrl"] == "C52010"
    assert sorted(out) == [1, 2, 4, 6, 7, 8, 9, 10, 15, 16]

    assert api.parse_monitor(page("n2_580000.htm")) == {
        1: {"name": "Raumtemp", "value": 22.3, "unit": "°C"}}

    assert api.parse_options(
        ' <select name="blw91A12001" onChange="blw.submit()"><option value="1">AUS</option>'
        '<option value="2">EIN</option><option value="3"selected="selected">AUTO</option></select>'
    ) == ("blw91A12001", {"AUS": "1", "EIN": "2", "AUTO": "3"})


if __name__ == "__main__":
    test_parse()
    print("ok")
