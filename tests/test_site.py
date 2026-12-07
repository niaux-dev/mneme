import importlib.util
from pathlib import Path


def test_site_builds(tmp_path):
    path = Path(__file__).parent.parent / "tools" / "build_site.py"
    spec = importlib.util.spec_from_file_location("build_site", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    index = mod.build(tmp_path)
    html = index.read_text()
    assert html.count('<article class="item">') == 8
    assert (tmp_path / "schemas" / "record-1.json").exists()
    assert (tmp_path / "examples" / "pie_generated.mneme.parquet").exists()
