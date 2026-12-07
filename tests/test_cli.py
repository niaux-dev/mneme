import json
import shutil

from mneme.cli import main

from conftest import CONF


def test_cli(tmp_path, capsys, expected):
    for f in CONF.glob("*.mneme.*"):
        shutil.copy(f, tmp_path)
    assert main(["verify", str(tmp_path)]) == 0
    p = tmp_path / "pie_generated.mneme.json"
    assert main(["signoff", str(p), "approved", "--by", "alice"]) == 0
    assert main(["classify", str(p), "internal", "--group", "itk", "--by", "alice"]) == 0
    assert main(["convert", str(p), str(tmp_path / "pie.mneme.parquet")]) == 0
    capsys.readouterr()
    assert main(["info", str(tmp_path / "pie.mneme.parquet")]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["signoffs"] == ["approved (alice)"] and info["confidentiality"]["level"] == "internal"
    db = str(tmp_path / "c.sqlite")
    assert main(["catalogue", "add", db, str(tmp_path)]) == 0
    capsys.readouterr()
    assert main(["catalogue", "search", db, "--signoff", "approved", "--group", "itk", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["kind"] for r in rows] == ["pie"]
    assert main(["catalogue", "show", db, rows[0]["id"]]) == 0
    assert main(["schema", "record"]) == 0
    capsys.readouterr()
    assert main(["methods"]) == 0
    assert "estimated" in capsys.readouterr().out
