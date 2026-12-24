"""``ovos.intent.disable`` acts on the session that the message carries.

OVOS-INTENT-4 §8.5: a disable under a named session suppresses the intent for
that session only. A disable under the default session is device-wide, because
every session inherits the default registrations (§11.2).
"""
import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_spec_tools import SpecMessage
from ovos_utils.fakebus import FakeBus

from padacioso.opm import PadaciosoPipeline

INTENT = "music.skill:play_music"
SAMPLES = ["play {query}"]
TARGET = {"skill_id": "music.skill", "intent_name": "play_music"}


def register_template(bus, lang="en-US", samples=SAMPLES):
    bus.emit(Message(SpecMessage.INTENT_REGISTER_TEMPLATE.value,
                     {**TARGET, "lang": lang, "samples": samples}))


def register_legacy(bus):
    bus.emit(Message("padatious:register_intent",
                     {"name": INTENT, "lang": "en-US", "samples": SAMPLES}))


def in_session(session_id):
    return {"session": Session(session_id).serialize()}


def toggle(pipeline, topic, session_id, **data):
    pipeline.bus.emit(Message(topic.value, {**TARGET, **data},
                              in_session(session_id)))


def matches(pipeline, session_id, utterance="play jazz", lang="en-US"):
    message = Message(SpecMessage.UTTERANCE.value, {}, in_session(session_id))
    match = pipeline.match_low([utterance], lang, message)
    return match is not None and match.match_type == INTENT


@pytest.fixture(params=[register_template, register_legacy])
def pipeline(request):
    pipeline = PadaciosoPipeline(FakeBus(), {"fuzz": False})
    request.param(pipeline.bus)
    assert matches(pipeline, "session-one")
    assert matches(pipeline, "session-two")
    assert matches(pipeline, "default")
    return pipeline


def test_disable_in_a_named_session_leaves_the_other_sessions(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    assert not matches(pipeline, "session-one")
    assert matches(pipeline, "session-two")
    assert matches(pipeline, "default")


def test_enable_in_a_named_session_leaves_the_device_wide_disable(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "default")
    toggle(pipeline, SpecMessage.INTENT_ENABLE, "session-one")
    assert not matches(pipeline, "session-one")
    assert not matches(pipeline, "default")


@pytest.mark.parametrize("register", [register_template, register_legacy])
def test_re_registration_keeps_the_disable(pipeline, register):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    register(pipeline.bus)
    assert not matches(pipeline, "session-one")


def test_disable_in_the_default_session_is_device_wide(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "default")
    assert not matches(pipeline, "default")
    assert not matches(pipeline, "session-one")
    toggle(pipeline, SpecMessage.INTENT_ENABLE, "default")
    assert matches(pipeline, "default")
    assert matches(pipeline, "session-one")


@pytest.mark.parametrize("context", [
    {}, {"session": None}, {"session": {}}, {"session": {"session_id": None}},
])
def test_disable_without_a_session_id_is_device_wide(pipeline, context):
    pipeline.bus.emit(Message(SpecMessage.INTENT_DISABLE.value, TARGET, context))
    assert not matches(pipeline, "default")
    assert not matches(pipeline, "session-one")


def test_enable_re_arms_the_session(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    toggle(pipeline, SpecMessage.INTENT_ENABLE, "session-one")
    assert matches(pipeline, "session-one")


def test_enable_in_the_default_session_leaves_the_named_session(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    toggle(pipeline, SpecMessage.INTENT_ENABLE, "default")
    assert not matches(pipeline, "session-one")


# The bus sends a deregistration on the OVOS-INTENT-4 topic and on the legacy
# topic. A direct call tests one handler at a time.
@pytest.mark.parametrize("session_id", ["session-one", "default"])
@pytest.mark.parametrize("handler,data", [
    ("handle_deregister_intent", TARGET),
    ("handle_deregister_skill", {"skill_id": "music.skill"}),
    ("handle_detach_intent", {"intent_name": INTENT}),
    ("handle_detach_intent", {"intent_name": INTENT + ".intent"}),
    ("handle_detach_skill", {"skill_id": "music.skill"}),
])
def test_deregistration_resets_the_disable(pipeline, handler, data, session_id):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, session_id)
    getattr(pipeline, handler)(Message("deregister", data))
    register_template(pipeline.bus)
    assert matches(pipeline, "session-one")


def test_a_removal_that_removes_nothing_keeps_the_disable():
    pipeline = PadaciosoPipeline(FakeBus(), {"fuzz": False})
    target = {"skill_id": "music.skill", "intent_name": "play_music.intent"}
    pipeline.handle_register_template(Message(
        "register", {**target, "lang": "en-US", "samples": SAMPLES}))
    assert pipeline.calc_intent("play jazz", "en-US") is not None
    pipeline.handle_disable_intent(Message("disable", target))
    pipeline.handle_deregister_intent(Message("deregister", target))
    assert pipeline.calc_intent("play jazz", "en-US") is None


def test_disable_and_enable_act_on_one_language(pipeline):
    pipeline.containers["pt-PT"] = type(pipeline.containers["en-US"])(False)
    register_template(pipeline.bus, "pt-PT", ["toca {query}"])
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one", lang="en-US")
    assert not matches(pipeline, "session-one")
    assert matches(pipeline, "session-one", "toca jazz", "pt-PT")
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    toggle(pipeline, SpecMessage.INTENT_ENABLE, "session-one", lang="en-US")
    assert matches(pipeline, "session-one")
    assert not matches(pipeline, "session-one", "toca jazz", "pt-PT")


def test_disable_of_an_unregistered_intent_changes_nothing():
    pipeline = PadaciosoPipeline(FakeBus(), {"fuzz": False})
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    register_template(pipeline.bus)
    assert matches(pipeline, "session-one")
