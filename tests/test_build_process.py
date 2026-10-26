"""Identity races in the exact helper shipped to the web coordinator, without real signals."""
import importlib.util
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "build_process", Path(__file__).parents[1] / "web/scripts/build-process.py"
)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def test_scan_rejects_root_replaced_during_table_read():
    table = {77: {"pid": 77, "ppid": 1, "start": 200},
             78: {"pid": 78, "ppid": 77, "start": 201}}
    with patch.object(helper.os, "listdir", return_value=["77", "78"]), patch.object(
        helper, "identity", side_effect=table.get
    ):
        assert helper.scan_tree({"pid": 77, "start": 100}) == []


def test_pin_rejects_pid_reused_before_identity_validation():
    with patch.object(helper.os, "pidfd_open", return_value=40), patch.object(
        helper, "identity", return_value={"pid": 77, "start": 200}
    ), patch.object(helper.os, "close") as close:
        assert helper.pin({"pid": 77, "start": 100}) is None
        close.assert_called_once_with(40)


def test_signals_use_the_pinned_handle_even_if_numeric_pid_is_reused():
    with patch.object(helper.os, "pidfd_open", return_value=40), patch.object(
        helper, "identity", return_value={"pid": 77, "start": 100}
    ), patch.object(helper.signal, "pidfd_send_signal") as send, patch.object(
        helper.os, "kill"
    ) as numeric_kill:
        fd = helper.pin({"pid": 77, "start": 100})
        helper.send(fd, helper.signal.SIGTERM)
        send.assert_called_once_with(40, helper.signal.SIGTERM)
        numeric_kill.assert_not_called()


def test_tree_with_replaced_root_never_signals_replacement_children():
    with patch.object(helper, "pin", return_value=40), patch.object(
        helper, "scan_tree", return_value=[]
    ), patch.object(helper.os, "close"), patch.object(helper, "send") as send, patch.object(
        helper.select, "poll"
    ) as poll:
        poll.return_value.poll.return_value = [(40, 1)]
        helper.stop_tree({"pid": 77, "start": 100}, 0.1)
        assert {call.args[0] for call in send.call_args_list} == {40}
        assert helper.signal.SIGKILL not in [call.args[1] for call in send.call_args_list]


def test_scan_rechecks_root_after_reading_the_entire_table():
    old = {"pid": 77, "ppid": 1, "start": 100}
    replacement_child = {"pid": 78, "ppid": 77, "start": 201}
    replacement = {"pid": 77, "ppid": 1, "start": 200}
    with patch.object(helper.os, "listdir", return_value=["77", "78"]), patch.object(
        helper, "identity", side_effect=[old, replacement_child, replacement]
    ):
        assert helper.scan_tree({"pid": 77, "start": 100}) == []
