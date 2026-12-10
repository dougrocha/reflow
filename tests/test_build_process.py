"""Identity races in the exact helper shipped to the web coordinator, without real signals."""
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest

spec = importlib.util.spec_from_file_location(
    "build_process", Path(__file__).parents[1] / "web/scripts/build-process.py"
)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def test_stop_resumes_every_pinned_process_when_it_fails_midway():
    sent = []
    tree = [{"pid": 77, "ppid": 1, "start": 100}, {"pid": 78, "ppid": 77, "start": 101}]
    with patch.object(helper, "pin", side_effect=[40, 41]), patch.object(
        helper, "scan_tree", side_effect=[tree, RuntimeError("scan failed")]
    ), patch.object(helper, "send", side_effect=lambda fd, sig: sent.append((fd, sig))), patch.object(
        helper.os, "close"
    ):
        with pytest.raises(RuntimeError, match="scan failed"):
            helper.stop_tree({"pid": 77, "start": 100}, 1)
    assert (40, helper.signal.SIGSTOP) in sent and (41, helper.signal.SIGSTOP) in sent
    assert sent[-2:] == [(40, helper.signal.SIGCONT), (41, helper.signal.SIGCONT)]
    assert {fd for fd, _ in sent} == {40, 41}


# The real helper, held in its frozen window: the stop has frozen the root and ignores the
# interruptions, and its scan of the descendants waits for a line on stdin. Without the hold that
# window lasts a few milliseconds, which a test under load can miss.


