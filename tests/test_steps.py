import dataclasses

from reflow import cli, steps
from reflow.convert import Summary


def test_every_step_has_a_summary_field_and_a_report_line():
    keys = [step.key for step in steps.STEPS]
    assert len(set(keys)) == len(keys)
    assert set(keys) == set(cli.REPORTS)
    assert set(keys) <= {f.name for f in dataclasses.fields(Summary)}
