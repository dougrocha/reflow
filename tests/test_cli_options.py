"""`convert` and `convert-many` take their settings from the fields of Options (reflow.run.option):
a field cannot be added without saying whether it is a setting, and a setting cannot be missing
from a command that takes it."""


from typer.testing import CliRunner

import reflow.cli as cli
from conftest import make_pdf

runner = CliRunner()

# Fields that are not command-line settings, and why.




def test_convert_many_takes_the_settings_it_used_to_lack(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "convert_many", lambda docs, **kw: seen.update(kw) or [])
    pdf = make_pdf(tmp_path / "a.pdf", ["text"])
    result = runner.invoke(cli.app, [
        "convert-many", str(pdf), str(tmp_path / "out"), "--jobs", "1", "--allow-restricted",
        "--assist-form-repair", "--assist-form-repair-max-calls", "3",
        "--assist-page-vision-max-pages", "7", "--assist-labels-max-calls", "2",
        "--password", "pw"])
    assert result.exit_code == 0, result.output
    assert seen["allow_restricted"] and seen["assist_form_repair"] and seen["password"] == "pw"
    assert (seen["assist_form_repair_max_calls"], seen["assist_page_vision_max_pages"],
            seen["assist_labels_max_calls"]) == (3, 7, 2)
