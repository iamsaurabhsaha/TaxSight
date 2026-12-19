"""Regression tests for the CLI's staged-document quick flow."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rich.panel import Panel

import ai_tax_prep.cli.interview as cli_interview
from ai_tax_prep.core.tax_profile import TaxProfile


class ScriptedConsole:
    def __init__(self, responses=()):
        self._responses = iter(responses)
        self.prompts: list[str] = []
        self.output: list[str] = []

    def input(self, prompt: str) -> str:
        self.prompts.append(prompt)
        try:
            return next(self._responses)
        except StopIteration as exc:
            raise AssertionError(f"Unexpected prompt: {prompt}") from exc

    def print(self, *values, **_kwargs) -> None:
        rendered = []
        for value in values:
            if isinstance(value, Panel):
                rendered.append(str(value.renderable))
            else:
                rendered.append(str(value))
        self.output.append(" ".join(rendered))

    def status(self, *_args, **_kwargs):
        return nullcontext()

    @property
    def text(self) -> str:
        return "\n".join(self.output)


class ParserDouble:
    def __init__(self, documents, *, leave_unapplied=False):
        self.documents = [dict(document) for document in documents]
        self.leave_unapplied = leave_unapplied
        self.review_calls: list[tuple[str, str, dict | None]] = []
        self.apply_calls: list[str] = []

    def get_documents(self):
        return [dict(document) for document in self.documents]

    def review_document(self, document_id, action, corrected_data=None):
        self.review_calls.append((document_id, action, corrected_data))
        document = self._document(document_id)
        document["review_status"] = {
            "accept": "accepted",
            "correct": "corrected",
            "reject": "rejected",
        }[action]
        if corrected_data is not None:
            document["extracted_data"] = corrected_data
        return dict(document)

    def apply_reviewed_document(self, document_id, profile):
        self.apply_calls.append(document_id)
        if not self.leave_unapplied:
            self._document(document_id)["applied"] = True
        return profile

    def _document(self, document_id):
        return next(document for document in self.documents if document["id"] == document_id)


def _pending_document():
    return {
        "id": "doc-1",
        "document_id": "doc-1",
        "original_filename": "w2.pdf",
        "doc_type": "w2",
        "review_status": "pending",
        "applied": False,
        "extracted_data": {
            "employer_name": "Example Employer",
            "wages": 50_000.0,
            "federal_withholding": 5_000.0,
        },
    }


def _quick_engine():
    engine = MagicMock()
    engine.session_id = "session-1"
    engine.llm = object()
    engine.profile = TaxProfile()
    engine._get_document_summary.return_value = "W-2 wages: $50,000"
    return engine


def _install_parser(monkeypatch, parser):
    monkeypatch.setattr(
        "ai_tax_prep.documents.parser.DocumentParser",
        lambda *_args, **_kwargs: parser,
    )


def _install_session(monkeypatch):
    session = SimpleNamespace(id="session-1", name="quick-flow", tax_year=2025)
    manager = MagicMock()
    manager.get_session.return_value = session
    monkeypatch.setattr(
        "ai_tax_prep.core.session.SessionManager",
        lambda: manager,
    )
    return session


def test_document_upload_copy_says_staged_and_not_applied(monkeypatch):
    console = ScriptedConsole()
    monkeypatch.setattr(cli_interview, "console", console)
    engine = MagicMock()
    engine.upload_document.return_value = {
        "success": True,
        "doc_type": "w2",
        "confidence": 0.95,
        "extracted_data": {"wages": 50_000.0},
        "extraction_needs_review": False,
    }

    assert cli_interview._handle_document_upload(engine, "w2.pdf") is True

    assert "staged for review" in console.text.lower()
    assert "no document values have been applied yet" in console.text.lower()
    assert "data applied to your profile" not in console.text.lower()


@pytest.mark.parametrize("answer", ["no", "later", "upload more"])
def test_finish_returns_false_without_calculation_when_review_is_deferred(monkeypatch, answer):
    console = ScriptedConsole([answer])
    monkeypatch.setattr(cli_interview, "console", console)
    parser = ParserDouble([_pending_document()])
    _install_parser(monkeypatch, parser)
    calculate = MagicMock(return_value=True)
    monkeypatch.setattr(cli_interview, "_run_auto_calculate", calculate)

    assert cli_interview._finish_document_upload(_quick_engine()) is False
    calculate.assert_not_called()
    assert parser.review_calls == []
    assert parser.apply_calls == []


def test_finish_returns_false_without_calculation_when_review_remains_unresolved(
    monkeypatch,
):
    console = ScriptedConsole(["accept"])
    monkeypatch.setattr(cli_interview, "console", console)
    parser = ParserDouble([_pending_document()], leave_unapplied=True)
    _install_parser(monkeypatch, parser)
    calculate = MagicMock(return_value=True)
    monkeypatch.setattr(cli_interview, "_run_auto_calculate", calculate)

    assert cli_interview._finish_document_upload(_quick_engine()) is False
    calculate.assert_not_called()
    assert parser.review_calls == [("doc-1", "accept", None)]
    assert parser.apply_calls == ["doc-1"]
    assert "remain unresolved" in console.text.lower()


@pytest.mark.parametrize(
    ("responses", "expected_action", "should_apply"),
    [
        (["accept"], "accept", True),
        (
            ["correct", "wages=60000; federal_withholding=6000"],
            "correct",
            True,
        ),
        (["reject"], "reject", False),
    ],
)
def test_review_actions_use_parser_review_and_apply(monkeypatch, responses, expected_action, should_apply):
    console = ScriptedConsole(responses)
    monkeypatch.setattr(cli_interview, "console", console)
    parser = ParserDouble([_pending_document()])
    engine = _quick_engine()

    assert cli_interview._review_and_apply_documents(engine, parser, parser.get_documents())

    document_id, action, corrected = parser.review_calls[0]
    assert document_id == "doc-1"
    assert action == expected_action
    assert parser.apply_calls == (["doc-1"] if should_apply else [])
    if expected_action == "correct":
        assert corrected["wages"] == 60_000
        assert corrected["federal_withholding"] == 6_000


def test_finish_returns_true_and_completes_session_only_after_success(monkeypatch):
    console = ScriptedConsole(["accept", "no", "standard"])
    monkeypatch.setattr(cli_interview, "console", console)
    parser = ParserDouble([_pending_document()])
    _install_parser(monkeypatch, parser)
    session = _install_session(monkeypatch)
    calculate = MagicMock(return_value=True)
    set_status = MagicMock()
    monkeypatch.setattr(cli_interview, "_run_auto_calculate", calculate)
    monkeypatch.setattr(cli_interview, "_set_session_status", set_status)
    engine = _quick_engine()

    assert cli_interview._finish_document_upload(engine) is True

    calculate.assert_called_once_with(engine, session)
    set_status.assert_called_once_with(engine, "completed")
    assert "$15,750 single/MFS" in console.text
    assert "$31,500 MFJ/QSS" in console.text
    assert "$23,625 HOH" in console.text


def test_finish_returns_false_and_keeps_session_open_after_calculation_failure(
    monkeypatch,
):
    console = ScriptedConsole(["accept", "no", "auto"])
    monkeypatch.setattr(cli_interview, "console", console)
    parser = ParserDouble([_pending_document()])
    _install_parser(monkeypatch, parser)
    session = _install_session(monkeypatch)
    calculate = MagicMock(return_value=False)
    set_status = MagicMock()
    monkeypatch.setattr(cli_interview, "_run_auto_calculate", calculate)
    monkeypatch.setattr(cli_interview, "_set_session_status", set_status)
    engine = _quick_engine()

    assert cli_interview._finish_document_upload(engine) is False

    calculate.assert_called_once_with(engine, session)
    set_status.assert_called_once_with(engine, "in_progress")
    assert all(call.args[1] != "completed" for call in set_status.call_args_list)


def test_itemized_quick_flow_preserves_actual_salt_input_for_tax_engine(monkeypatch):
    console = ScriptedConsole(["accept", "no", "itemized", "50000", "12000", "1000"])
    monkeypatch.setattr(cli_interview, "console", console)
    parser = ParserDouble([_pending_document()])
    _install_parser(monkeypatch, parser)
    _install_session(monkeypatch)
    monkeypatch.setattr(cli_interview, "_run_auto_calculate", lambda *_args: False)
    monkeypatch.setattr(cli_interview, "_set_session_status", MagicMock())
    engine = _quick_engine()

    assert cli_interview._finish_document_upload(engine) is False

    deductions = engine.profile.itemized_deductions
    assert deductions.state_local_taxes == 50_000
    assert deductions.mortgage_interest == 12_000
    assert deductions.charitable_cash == 1_000
    assert any("Actual state/local taxes paid (SALT)" in prompt for prompt in console.prompts)
    assert all("max $10K" not in prompt for prompt in console.prompts)


def _minimal_calculation_result():
    return {
        "federal_refund_or_owed": 0,
        "state_refund_or_owed": 0,
        "total_refund_or_owed": 0,
        "effective_total_rate": 0,
    }


def test_run_auto_calculate_reports_success_and_failure(monkeypatch):
    session = SimpleNamespace(id="session-1", name="quick-flow")
    engine = SimpleNamespace(profile=TaxProfile())

    success_console = ScriptedConsole(["no", "no"])
    monkeypatch.setattr(cli_interview, "console", success_console)
    tax_engine = MagicMock()
    tax_engine.calculate.return_value = _minimal_calculation_result()
    monkeypatch.setattr(
        "ai_tax_prep.tax.engine.TaxEngine",
        lambda **_kwargs: tax_engine,
    )
    assert cli_interview._run_auto_calculate(engine, session) is True

    failure_console = ScriptedConsole()
    monkeypatch.setattr(cli_interview, "console", failure_console)
    tax_engine.calculate.side_effect = RuntimeError("calculation failed")
    assert cli_interview._run_auto_calculate(engine, session) is False
    assert "error calculating taxes" in failure_console.text.lower()


def test_run_loop_stays_open_when_document_finish_returns_false(monkeypatch):
    console = ScriptedConsole(["done", "/quit"])
    monkeypatch.setattr(cli_interview, "console", console)
    session = SimpleNamespace(id="session-1", name="quick-flow", tax_year=2025)
    manager = MagicMock()
    manager.get_session_by_name.return_value = session
    monkeypatch.setattr(cli_interview, "SessionManager", lambda: manager)
    engine = MagicMock()
    engine._get_document_summary.return_value = "Staged W-2"
    monkeypatch.setattr(cli_interview, "InterviewEngine", lambda **_kwargs: engine)
    monkeypatch.setattr(cli_interview, "_display_step_message", MagicMock())
    finish = MagicMock(return_value=False)
    monkeypatch.setattr(cli_interview, "_finish_document_upload", finish)

    cli_interview.run_interview(session_name="quick-flow")

    finish.assert_called_once_with(engine)
    assert len(console.prompts) == 2
    engine.process_user_input.assert_not_called()


def test_manual_terminal_step_remains_in_progress_when_calculation_fails(
    monkeypatch,
):
    console = ScriptedConsole(["final answer"])
    monkeypatch.setattr(cli_interview, "console", console)
    session = SimpleNamespace(id="session-1", name="quick-flow", tax_year=2025)
    manager = MagicMock()
    manager.get_session_by_name.return_value = session
    monkeypatch.setattr(cli_interview, "SessionManager", lambda: manager)
    engine = MagicMock()
    engine._get_document_summary.return_value = "No documents uploaded yet."
    engine.process_user_input.return_value = {
        "response": "",
        "warnings": [],
        "action": "complete",
    }
    monkeypatch.setattr(cli_interview, "InterviewEngine", lambda **_kwargs: engine)
    monkeypatch.setattr(cli_interview, "_display_step_message", MagicMock())
    monkeypatch.setattr(cli_interview, "Progress", lambda *_args, **_kwargs: nullcontext())
    monkeypatch.setattr(cli_interview, "_run_auto_calculate", lambda *_args: False)
    set_status = MagicMock()
    monkeypatch.setattr(cli_interview, "_set_session_status", set_status)

    cli_interview.run_interview(session_name="quick-flow")

    set_status.assert_called_once_with(engine, "in_progress")
