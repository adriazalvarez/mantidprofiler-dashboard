"""Names on the compare figures."""

from mantidprofiler_dashboard.app.main import compare_label
from mantidprofiler_dashboard.figures.compare import describe, script_names


def test_legend_uses_the_class_name_unless_two_scripts_share_it():
    names = script_names(["GemTest.CreateVanadiumTest", "PolarisTest.CreateVanadiumTest", "SXD.IntegrateData", "a.py"])
    assert names == {
        "GemTest.CreateVanadiumTest": "GemTest.CreateVanadiumTest",
        "PolarisTest.CreateVanadiumTest": "PolarisTest.CreateVanadiumTest",
        "SXD.IntegrateData": "IntegrateData",
        "a.py": "a",
    }


def test_legend_uses_the_script_file_name_unless_two_scripts_share_it():
    scripts = ["src/Reflectometry/polref.py", "src/Examples/reduce.py", "src/Other/reduce.py", "a.py"]
    assert script_names(scripts) == {
        "src/Reflectometry/polref.py": "polref",
        "src/Examples/reduce.py": "src/Examples/reduce.py",
        "src/Other/reduce.py": "src/Other/reduce.py",
        "a.py": "a",
    }


def test_describe():
    assert [describe(0.123), describe(-0.04), describe(0.0001)] == ["12.3% slower", "4.0% faster", "no change"]


def test_column_label_image_then_batch_parts():
    row = {"image": "mantid:7.0.0", "batch": "Diffraction sample · 2026-12-16"}
    assert compare_label(row) == "<b>mantid:7.0.0</b><br>Diffraction sample<br>2026-12-16"
