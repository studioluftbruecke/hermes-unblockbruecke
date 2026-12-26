"""Is a person there to approve? The one rule every Studio Luftbrücke plugin follows."""
import contextlib
import sys
import types

import pytest
from ub_fakes import FakeCtx, deck_doc, hermes_module, load_plugin, make_store, sub, write_user_deck

bridge = sub("bridge")
needs_hermes = pytest.mark.skipif(hermes_module("gateway.session_context") is None, reason="Hermes is not importable here")
READ_MARKER = bridge._finite_turn  # the real reader; conftest replaces it with an attended stand-in per test
NO_SIGNAL = "this Hermes version does not say whether a person is present, so writes are refused; update the plugin"


def finite_module(monkeypatch, answer):
    """Stand in for gateway.session_finite: `answer` is what finite_turn_required returns, an exception
    it raises, or None for a Hermes without the module."""
    monkeypatch.setattr(bridge, "_finite_turn", READ_MARKER)
    if answer is None:
        monkeypatch.setitem(sys.modules, "gateway.session_finite", None)
        return
    mod = types.ModuleType("gateway.session_finite")

    def finite_turn_required():
        if isinstance(answer, BaseException):
            raise answer
        return answer

    mod.finite_turn_required = finite_turn_required
    monkeypatch.setitem(sys.modules, "gateway.session_finite", mod)


@pytest.mark.parametrize("host", [False, True])
def test_an_attended_desktop_chat_may_write(tmp_path, monkeypatch, host):
    finite_module(monkeypatch, False)
    if host:
        monkeypatch.setenv("HERMES_PLUGIN_HOST_PROCESS", "1")
    assert bridge.unattended_reason(FakeCtx(tmp_path, surface="desktop")) is None


def test_a_gateway_admitted_single_query_turn_is_unattended(tmp_path, monkeypatch):
    finite_module(monkeypatch, True)
    assert "single-query" in bridge.unattended_reason(FakeCtx(tmp_path, surface="desktop"))


@pytest.mark.parametrize("answer", [None, RuntimeError("moved")], ids=["module missing", "call raises"])
@pytest.mark.parametrize("host", [False, True])
def test_no_readable_marker_fails_closed_with_one_sentence(tmp_path, monkeypatch, answer, host):
    finite_module(monkeypatch, answer)
    if host:
        monkeypatch.setenv("HERMES_PLUGIN_HOST_PROCESS", "1")
    assert bridge.unattended_reason(FakeCtx(tmp_path, surface="desktop")) == NO_SIGNAL


@pytest.mark.parametrize("platform", ["webhook", "msgraph_webhook", "api_server"])
def test_unattended_platforms(tmp_path, monkeypatch, platform):
    finite_module(monkeypatch, False)
    assert bridge.unattended_reason(FakeCtx(tmp_path, surface=platform)) is not None


def test_cron_and_single_query_env(tmp_path, monkeypatch):
    finite_module(monkeypatch, False)
    monkeypatch.setenv("HERMES_CRON_SESSION", "1")
    assert bridge.unattended_reason(FakeCtx(tmp_path)) == "a scheduled job"
    monkeypatch.delenv("HERMES_CRON_SESSION")
    monkeypatch.setenv("HERMES_SINGLE_QUERY_SESSION", "1")
    assert "single-query" in bridge.unattended_reason(FakeCtx(tmp_path))


def test_a_cron_execution_seen_through_ctx_is_unattended(tmp_path, monkeypatch):
    finite_module(monkeypatch, False)
    ctx = FakeCtx(tmp_path)
    ctx.current_cron_execution = lambda: {"job_id": "j1"}
    assert bridge.unattended_reason(ctx) == "a scheduled job"


def test_the_agent_tool_refusal_names_the_missing_signal(tmp_path, monkeypatch):
    finite_module(monkeypatch, None)
    ctx = FakeCtx(tmp_path / "data")
    load_plugin().register(ctx)
    out = ctx.call("unblockbruecke_decks", action="switch", deck="coding", auto=True)
    assert out["ok"] is False and out["error"] == "unattended" and NO_SIGNAL in out["message"]


@pytest.mark.parametrize("surface,unattended", [("", True), ("cli", True), ("oneshot", True),
                                                ("desktop", False), ("tui", False), ("telegram", False)])
def test_inside_the_plugin_host_a_cli_or_one_shot_surface_is_unattended(tmp_path, monkeypatch, surface, unattended):
    """Inside the plugin host the turn's own one-shot markers are not visible, so a CLI, one-shot or unknown
    surface counts as unattended; Desktop, the TUI and messaging chats keep the approval card."""
    finite_module(monkeypatch, False)
    monkeypatch.setenv("HERMES_PLUGIN_HOST_PROCESS", "1")
    reason = bridge.unattended_reason(FakeCtx(tmp_path, surface=surface))
    assert (reason is not None) is unattended
    if unattended:
        assert "plugins.isolation" in reason


ORIGINS = ("process_notification", "delegation_result", "kanban_wake")


def agent_writes(ctx, tmp_path) -> list:
    """The answers of the agent's deck writes, each on a deck that is there."""
    store, exported = make_store(tmp_path), tmp_path / "out.yaml"
    write_user_deck(store, deck_doc("mine"))
    exported.unlink(missing_ok=True)
    out = [ctx.call("unblockbruecke_decks", action="switch", deck="mine", auto=True),
           ctx.call("unblockbruecke_decks", action="export", deck="mine", path=str(exported)),
           ctx.call("unblockbruecke_decks", action="delete", deck="mine")]
    kept = (store.path("decks", "mine.yaml").exists(), not exported.exists())
    assert kept == ((False, False) if out[0]["ok"] else (True, True))
    return out


@pytest.mark.parametrize("origin", [*ORIGINS, "a_value_added_later"])
def test_a_turn_hermes_started_itself_writes_nothing_and_says_how_to_go_on(tmp_path, monkeypatch, origin):
    finite_module(monkeypatch, False)
    ctx = FakeCtx(tmp_path / "data", surface="telegram", origin=origin)
    load_plugin().register(ctx)
    for out in agent_writes(ctx, tmp_path):
        assert out["ok"] is False and out["error"] == "unattended", out
        assert "ask the user to confirm in a message" in out["message"]
    ctx.origin = None  # the user answered: Hermes names no origin any more
    assert all(out["ok"] for out in agent_writes(ctx, tmp_path))


@needs_hermes
def test_every_origin_hermes_names_is_refused_until_a_person_joins_the_turn(tmp_path, monkeypatch):
    """Through Hermes' own turn event, so a new producer there is covered here."""
    finite_module(monkeypatch, False)
    event_mod = hermes_module("gateway.platforms.event")
    turn_event = hermes_module("gateway.session_context")._SESSION_TURN_EVENT
    ctx = FakeCtx(tmp_path / "data", surface="telegram")
    ctx.turn_origin = hermes_module("hermes_cli.plugin_session").turn_origin
    load_plugin().register(ctx)
    subagent = hermes_module("agent.delegation_context").delegated_child_context
    assert set(ORIGINS) <= event_mod.TURN_ORIGINS
    for origin in sorted(event_mod.TURN_ORIGINS):
        event = event_mod.MessageEvent(text="done")
        event.set_turn_origin(origin)
        token = turn_event.set(event)
        try:
            for turn in (contextlib.nullcontext, subagent):
                with turn():
                    answers = agent_writes(ctx, tmp_path)
                assert {out.get("error") for out in answers} == {"unattended"}, (origin, turn)
            event.clear_turn_origin()  # what Hermes does when the user's message joins the turn
            for turn in (contextlib.nullcontext, subagent):
                with turn():
                    answers = agent_writes(ctx, tmp_path)
                assert all(out["ok"] for out in answers), (origin, turn)
        finally:
            turn_event.reset(token)


@needs_hermes
def test_a_subagent_of_a_turn_a_person_started_may_write(tmp_path, monkeypatch):
    finite_module(monkeypatch, False)
    turn_event = hermes_module("gateway.session_context")._SESSION_TURN_EVENT
    ctx = FakeCtx(tmp_path / "data", surface="telegram")
    ctx.turn_origin = hermes_module("hermes_cli.plugin_session").turn_origin
    load_plugin().register(ctx)
    token = turn_event.set(hermes_module("gateway.platforms.event").MessageEvent(text="please"))
    try:
        with hermes_module("agent.delegation_context").delegated_child_context():
            assert all(out["ok"] for out in agent_writes(ctx, tmp_path))
    finally:
        turn_event.reset(token)


@needs_hermes
@pytest.mark.parametrize("moved", [True, False], ids=["moved away", "raises"])
def test_the_turn_behind_a_subagent_cannot_be_read(tmp_path, monkeypatch, moved):
    """A Hermes where the private reader moved keeps the public answer; a reader that fails counts as unattended."""
    finite_module(monkeypatch, False)
    context = hermes_module("gateway.session_context")

    def boom():
        raise RuntimeError("no turn")

    if moved:
        monkeypatch.delattr(context, "bound_turn_origin")
    else:
        monkeypatch.setattr(context, "bound_turn_origin", boom)
    assert bridge.unattended_reason(FakeCtx(tmp_path)) == (None if moved else bridge.SELF_STARTED)


def test_a_turn_origin_that_cannot_be_read_counts_as_unattended(tmp_path, monkeypatch):
    finite_module(monkeypatch, False)
    ctx = FakeCtx(tmp_path)

    def boom():
        raise RuntimeError("the gateway did not answer")

    ctx.turn_origin = boom
    assert "ask the user to confirm in a message" in bridge.unattended_reason(ctx)


def test_a_hermes_without_turn_origin_keeps_its_answer(tmp_path, monkeypatch):
    finite_module(monkeypatch, False)
    ctx = FakeCtx(tmp_path)
    ctx.turn_origin = None
    assert bridge.unattended_reason(ctx) is None
