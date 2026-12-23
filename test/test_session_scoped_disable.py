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
    message = Message("ovos.utterance.handle", {}, in_session(session_id))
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


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="padacioso#98")
def test_disable_in_a_named_session_leaves_the_other_sessions(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    assert not matches(pipeline, "session-one")
    assert matches(pipeline, "session-two")
    assert matches(pipeline, "default")


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="padacioso#98")
def test_enable_in_a_named_session_leaves_the_device_wide_disable(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "default")
    toggle(pipeline, SpecMessage.INTENT_ENABLE, "session-one")
    assert not matches(pipeline, "session-one")
    assert not matches(pipeline, "default")


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="padacioso#99")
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


def test_disable_without_a_session_is_device_wide(pipeline):
    pipeline.bus.emit(Message(SpecMessage.INTENT_DISABLE.value, TARGET))
    assert not matches(pipeline, "default")
    assert not matches(pipeline, "session-one")


def test_enable_re_arms_the_session(pipeline):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    toggle(pipeline, SpecMessage.INTENT_ENABLE, "session-one")
    assert matches(pipeline, "session-one")


@pytest.mark.parametrize("topic,data", [
    (SpecMessage.INTENT_DEREGISTER.value, TARGET),
    (SpecMessage.SKILL_DEREGISTER.value, {"skill_id": "music.skill"}),
    ("detach_intent", {"intent_name": INTENT}),
    ("detach_skill", {"skill_id": "music.skill"}),
])
def test_deregistration_resets_the_disable(pipeline, topic, data):
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    pipeline.bus.emit(Message(topic, data))
    register_template(pipeline.bus)
    assert matches(pipeline, "session-one")


def test_disable_of_one_language_leaves_the_other_language(pipeline):
    pipeline.containers["pt-PT"] = type(pipeline.containers["en-US"])(False)
    register_template(pipeline.bus, "pt-PT", ["toca {query}"])
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one", lang="en-US")
    assert not matches(pipeline, "session-one")
    assert matches(pipeline, "session-one", "toca jazz", "pt-PT")


def test_disable_of_an_unregistered_intent_changes_nothing():
    pipeline = PadaciosoPipeline(FakeBus(), {"fuzz": False})
    toggle(pipeline, SpecMessage.INTENT_DISABLE, "session-one")
    register_template(pipeline.bus)
    assert matches(pipeline, "session-one")
