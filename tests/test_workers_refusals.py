"""Maple, 24/7 Mac build 16: a Control API read of Kick's rewards with Kick rewards off logged an ERROR with a whole
traceback ("background job control answer failed ... RewardError"). A refusal meant for the asker is one INFO line."""

import logging

import pytest

from sprigcast.control.native import ApiError
from sprigcast.core import workers
from sprigcast.rewards import RewardError


def _raise(exc):
    raise exc


@pytest.mark.parametrize("exc, kind", [(RewardError("Turn on Kick rewards, then sign in to Kick again once"),
                                        "RewardError"),
                                       (ApiError("not_found", "No sprig called 'Secret'."), "ApiError not_found")])
def test_a_refusal_is_one_info_line_without_its_words(exc, kind, caplog):
    with caplog.at_level(logging.INFO, logger=workers.log.name):
        future = workers.run(_raise, exc, name="control answer")
        with pytest.raises(type(exc)):
            future.result(5)
    lines = [r for r in caplog.records if r.name == workers.log.name]
    assert [(r.levelname, r.getMessage()) for r in lines] == [("INFO", f"background job control answer: refused ({kind})")]
    assert not any(r.exc_info for r in lines) and "Secret" not in caplog.text


def test_a_real_fault_still_logs_its_traceback(caplog):
    with caplog.at_level(logging.INFO, logger=workers.log.name):
        future = workers.run(_raise, ValueError("boom"), name="control answer")
        with pytest.raises(ValueError):
            future.result(5)
    record = next(r for r in caplog.records if r.name == workers.log.name)
    assert record.levelname == "ERROR" and record.exc_info
