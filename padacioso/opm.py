"""Intent service wrapping padacioso."""

from functools import lru_cache
from os.path import isfile
from typing import Optional, Dict, List, Set, Tuple, Union

from ovos_bus_client.client import MessageBusClient
from ovos_bus_client.message import Message
from ovos_bus_client.session import SessionManager, Session
from ovos_config.config import Configuration
from ovos_plugin_manager.templates.pipeline import ConfidenceMatcherPipeline, IntentHandlerMatch
from ovos_spec_tools import (closest_lang, standardize_lang, SpecMessage,
                             gate_satisfied, expand, MalformedTemplate,
                             context_slot_candidates)
from ovos_spec_tools.session import DEFAULT_SESSION_ID, resolve_session_id
from ovos_spec_tools import (REGISTERED_TYPES, MalformedTypedSlots,
                             declared_slot_types,
                             drop_unregistered_typed_slots,
                             validate_typed_slots)
from ovos_utils import flatten_list
from ovos_utils.fakebus import FakeBus
from ovos_utils.log import LOG, log_deprecation

from padacioso import IntentContainer as FallbackIntentContainer, _normalize


class PadaciosoIntent:
    """
    A set of data describing how a query fits into an intent
    Attributes:
        name (str): Name of matched intent
        sent (str): The input utterance associated with the intent
        conf (float): Confidence (from 0.0 to 1.0)
        matches (dict of str -> str): Key is the name of the entity and
            value is the extracted part of the sentence
    """

    def __init__(self, name, sent, matches=None, conf=0.0):
        self.name = name
        self.sent = sent
        self.matches = matches or {}
        self.conf = conf

    def __getitem__(self, item):
        return self.matches.__getitem__(item)

    def __contains__(self, item):
        return self.matches.__contains__(item)

    def get(self, key, default=None):
        return self.matches.get(key, default)

    def __repr__(self):
        return repr(self.__dict__)


class PadaciosoPipeline(ConfidenceMatcherPipeline):
    """Service class for padacioso intent matching."""

    def __init__(self, bus: Optional[Union[MessageBusClient, FakeBus]] = None,
                 config: Optional[Dict] = None):
        super().__init__(config=config or {}, bus=bus)

        core_config = Configuration()
        self.lang = standardize_lang(core_config.get("lang", "en-US"))
        langs = core_config.get('secondary_langs') or []
        if self.lang not in langs:
            langs.append(self.lang)
        langs = [standardize_lang(lang) for lang in langs]
        self.conf_high = self.config.get("conf_high") or 0.95
        self.conf_med = self.config.get("conf_med") or 0.8
        self.conf_low = self.config.get("conf_low") or 0.5
        self.workers = self.config.get("workers") or 4

        self.containers = {lang: FallbackIntentContainer(
            self.config.get("fuzz"), n_workers=self.workers)
            for lang in langs}

        # legacy padatious registration topics (back-compat)
        self.bus.on('padatious:register_intent', self.register_intent)
        self.bus.on('padatious:register_entity', self.register_entity)
        self.bus.on('detach_intent', self.handle_detach_intent)
        self.bus.on('detach_skill', self.handle_detach_skill)

        # OVOS-INTENT-4 registration topics. padacioso is a TEMPLATE engine,
        # so it consumes the template registration topic (§6) and ignores
        # ovos.intent.register.keyword (§11 conformance). Entity (§7) and
        # deregister/enable/disable (§8) are consumed too.
        self.bus.on(SpecMessage.INTENT_REGISTER_TEMPLATE.value, self.handle_register_template)
        self.bus.on(SpecMessage.ENTITY_REGISTER.value, self.handle_register_entity)
        self.bus.on(SpecMessage.INTENT_DEREGISTER.value, self.handle_deregister_intent)
        self.bus.on(SpecMessage.ENTITY_DEREGISTER.value, self.handle_deregister_entity)
        self.bus.on(SpecMessage.SKILL_DEREGISTER.value, self.handle_deregister_skill)
        self.bus.on(SpecMessage.INTENT_ENABLE.value, self.handle_enable_intent)
        self.bus.on(SpecMessage.INTENT_DISABLE.value, self.handle_disable_intent)

        self.registered_intents = []
        self.registered_entities = []
        # OVOS-INTENT-4 §8.5 — the internal names that are disabled, keyed by
        # (session_id, lang). The container keeps the definition;
        # ``calc_intent`` drops the disabled candidates.
        self._disabled_intents: Dict[Tuple[str, str], Set[str]] = {}
        # OVOS-CONTEXT-1 §6/§6.1 — optional requires_context/excludes_context
        # gating declarations, keyed by internal intent name. Independent of
        # lang and of the enable/disable/detach match state: retained until the
        # intent is deregistered/detached so a re-armed intent keeps its gate.
        self._intent_context_gates = {}
        # OVOS-INTENT-2 §4.3 — per-slot value blacklists, keyed by
        # (lang, internal intent name) -> {slot_name: [blacklisted values]}.
        # Registration is per language (a skill's native_langs loop calls
        # register_template/register_intent once per lang with that lang's
        # own blacklist), so the store must not collapse languages onto a
        # single intent-name key or only the last-registered lang survives.
        # A slot bound by the utterance to a blacklisted value is treated as
        # unresolved so the OVOS-CONTEXT-1 §7 slot fill can supply it from
        # session context.
        self._intent_slot_blacklists = {}
        self.max_words = 50  # if an utterance contains more words than this, don't attempt to match
        LOG.debug('Loaded Padacioso intent parser.')

    def _store_slot_blacklist(self, name: str, data: Dict, lang: str):
        """OVOS-INTENT-2 §4.3 — retain per-slot value blacklists for an intent.

        The registration payload may carry a ``slot_blacklist`` mapping (or a
        dict-typed ``blacklist``) keyed by slot name -> list of values that must
        never bind that slot. Absent/empty declarations clear any prior entry.
        Registration is per language, so the entry is keyed by (lang, name):
        a skill registering the same intent name in several languages must
        not have an earlier language's blacklist clobbered by a later one.
        """
        blacklist = data.get("slot_blacklist")
        if blacklist is None and isinstance(data.get("blacklist"), dict):
            # the intent-level ``blacklist`` (§6.1 suppression phrases) is a
            # list; a dict here is the per-slot exclusion contract instead.
            blacklist = data.get("blacklist")
        if blacklist:
            self._intent_slot_blacklists[(lang, name)] = {
                slot.lower(): list(values) for slot, values in blacklist.items()}
        else:
            self._intent_slot_blacklists.pop((lang, name), None)

    def _store_required_keywords(self, name: str, data: Dict, lang: str):
        """OVOS-INTENT-2 §4.5 — retain the keywords of which one must occur.

        The registration payload may carry ``required_keywords`` (OVOS-INTENT-4
        §6.1). A registration replaces the intent's prior keywords in this
        language, and an absent or empty list clears them. The keywords live
        in the container beside the intent, so a disable and enable keeps
        them.
        """
        container = self.containers[lang]
        container.required_keywords.pop(name, None)
        keywords = data.get("required_keywords")
        if keywords:
            container.require_keywords(name, list(keywords))

    def _store_slot_types(self, name: str, data: Dict, samples: List[str],
                          lang: str):
        """OVOS-INTENT-1 §5.6 — record the types the templates declare.

        The payload carries ``slot_types`` (OVOS-INTENT-4 §6.1) and the
        templates state them as ``{type:name}``; the payload wins and the
        templates fill the gap. Only registered types are kept: an unknown
        type has no map entry to bind from and degrades to ``{name}`` (§3.4).
        """
        declared = dict(declared_slot_types(samples) if samples else {})
        payload_types = data.get("slot_types")
        if isinstance(payload_types, dict):
            declared.update({str(k): str(v) for k, v in payload_types.items()})
        declared = {k: v for k, v in declared.items() if v in REGISTERED_TYPES}
        slot_types = self.containers[lang].slot_types
        if declared:
            slot_types[name] = declared
        else:
            slot_types.pop(name, None)

    @staticmethod
    def _value_blacklisted(value: str, blacklist: List[str]) -> bool:
        """OVOS-INTENT-2 §4.3 whole-value blacklist match.

        Matches ovos-padatious-pipeline-plugin's ``_fill_context_slots``: the
        ENTIRE bound value must equal a blacklist entry (word-list equality
        after lowercasing), not merely contain one. A multi-word value that
        happens to contain a blacklisted word ("the it crowd" vs ["it"],
        "her majesty" vs ["her"]) is a legitimate binding and must survive.
        """
        v_words = _normalize(value).split()
        for bad in blacklist:
            if v_words == _normalize(str(bad)).split():
                return True
        return False

    def _store_context_gate(self, name: str, data: Dict):
        """OVOS-CONTEXT-1 §6 — retain optional context gates for an intent.

        ``requires_context`` / ``excludes_context`` are each an optional list
        of bare-string keys or ``{"key","scope"}`` mappings (default private).
        Absent/empty declarations clear any prior gate for the name.
        """
        requires = data.get("requires_context")
        excludes = data.get("excludes_context")
        if requires or excludes:
            self._intent_context_gates[name] = (requires, excludes)
        else:
            self._intent_context_gates.pop(name, None)

    @staticmethod
    def _internal_name(skill_id: str, intent_name: str) -> str:
        """Compose the engine-internal namespaced intent name.

        padacioso stores intents under ``<skill_id>:<intent_name>`` (the
        match result's skill_id is derived by splitting on ``:``). OVOS-INTENT-4
        carries ``skill_id`` and ``intent_name`` as distinct fields (§3.2), so
        recompose the legacy form here.
        """
        if intent_name and skill_id and not intent_name.startswith(f"{skill_id}:"):
            return f"{skill_id}:{intent_name}"
        return intent_name or skill_id

    @property
    def padacioso_config(self) -> Dict:
        log_deprecation("self.padacioso_config is deprecated, access self.config directly instead", "1.0.0")
        return self.config

    @padacioso_config.setter
    def padacioso_config(self, val):
        log_deprecation("self.padacioso_config is deprecated, access self.config directly instead", "1.0.0")
        self.config = val

    def _match_level(self, utterances, limit, lang=None,
                     message: Optional[Message] = None) -> Optional[IntentHandlerMatch]:
        """Match intent and make sure a certain level of confidence is reached.

        Args:
            utterances (list of tuples): Utterances to parse, originals paired
                                         with optional normalized version.
            limit (float): required confidence level.
        """
        LOG.debug(f'Padacioso Matching confidence > {limit}')
        # call flatten in case someone is sending the old style list of tuples
        utterances = flatten_list(utterances)
        lang = standardize_lang(lang or self.lang)
        padacioso_intent = self.calc_intent(utterances, lang, message)
        if padacioso_intent is not None and padacioso_intent.conf > limit:
            skill_id = padacioso_intent.name.split(':')[0]
            return IntentHandlerMatch(match_type=padacioso_intent.name,
                               match_data=padacioso_intent.matches,
                               skill_id=skill_id,
                               utterance=padacioso_intent.sent)

    def match_high(self, utterances: List[str], lang: str, message: Message) -> Optional[IntentHandlerMatch]:
        """Intent matcher for high confidence.

        Args:
            utterances (list of tuples): Utterances to parse, originals paired
                                         with optional normalized version.
        """
        return self._match_level(utterances, self.conf_high, lang, message)

    def match_medium(self, utterances: List[str], lang: str, message: Message) -> Optional[IntentHandlerMatch]:
        """Intent matcher for medium confidence.

        Args:
            utterances (list of tuples): Utterances to parse, originals paired
                                         with optional normalized version.
        """
        return self._match_level(utterances, self.conf_med, lang, message)

    def match_low(self, utterances: List[str], lang: str, message: Message) -> Optional[IntentHandlerMatch]:
        """Intent matcher for low confidence.

        Args:
            utterances (list of tuples): Utterances to parse, originals paired
                                         with optional normalized version.
        """
        return self._match_level(utterances, self.conf_low, lang, message)

    def __detach_intent(self, intent_name, lang=None):
        """ Remove an intent if it has been registered.

        Args:
            intent_name (str): intent identifier
            lang (str, optional): only detach from this language's
                container. If omitted, detach from every configured
                language (legacy ``detach_intent``/``detach_skill`` and
                the OVOS-INTENT-4 deregister handlers intentionally want
                an all-langs detach when no lang is specified).
        """
        # Detach/removal must key off the same canonical name registration
        # collapsed onto, so unregistering by either the legacy `.intent`
        # alias or the OVOS-INTENT-4 canonical id works (ovos-core#831).
        intent_name = _dealias_intent_name(intent_name)
        if intent_name not in self.registered_intents:
            return
        target_langs = [lang] if lang else list(self.containers)
        for l in target_langs:
            if l in self.containers:
                self.containers[l].remove_intent(intent_name)
                self.containers[l].slot_types.pop(intent_name, None)
            # the blacklist store is keyed per (lang, name), so it is safe to
            # drop the entry for each detached language independently
            self._intent_slot_blacklists.pop((l, intent_name), None)
        # only drop the manifest/context-gate bookkeeping once the intent
        # is gone from every language container, otherwise a scoped detach
        # (e.g. re-registering one lang) would wrongly unregister an intent
        # that is still matchable in the other langs
        still_present = any(intent_name in c.intent_samples
                             for c in self.containers.values())
        if not still_present:
            self.registered_intents.remove(intent_name)
            self._intent_context_gates.pop(intent_name, None)
        # the container was mutated; drop stale cached matches
        _calc_padacioso_intent.cache_clear()

    def handle_detach_intent(self, message):
        """Messagebus handler for detaching padacioso intent.

        Args:
            message (Message): message triggering action
        """
        name = message.data.get('intent_name')
        self.__detach_intent(name)
        self._reset_disabled(_dealias_intent_name(name))

    def __detach_entity(self, name, lang):
        """ Remove an entity.

        Args:
            entity name
            entity lang
        """
        if lang in self.containers:
            self.containers[lang].remove_entity(name)
            # the container was mutated; drop stale cached matches
            _calc_padacioso_intent.cache_clear()

    def handle_detach_skill(self, message):
        """Messagebus handler for detaching all intents for skill.

        Args:
            message (Message): message triggering action
        """
        skill_id = message.data['skill_id']
        prefix = skill_id + ":"
        remove_list = [i for i in self.registered_intents if i.startswith(prefix)]
        for i in remove_list:
            self.__detach_intent(i)
            self._reset_disabled(i)
        for en in self.registered_entities:
            if en["name"].startswith(prefix):
                self.__detach_entity(en["name"], en["lang"])

    def _valid_samples(self, samples, topic, name, lang):
        """Drop malformed template samples, keeping the valid ones.

        OVOS-INTENT-4 §6.3/§5.3 — each sample that fails template expansion
        is skipped with a WARN naming the owning skill, the intent/entity,
        the lang, the topic and the reason; the remaining samples are still
        indexed. An empty return means the registration must be rejected.
        """
        skill_id = name.split(':')[0] if ':' in name else None
        valid = []
        for sample in samples:
            try:
                expand(sample)
                valid.append(sample)
            except MalformedTemplate as e:
                LOG.warning(f"skipping malformed sample on {topic}: "
                            f"skill_id={skill_id!r} name={name!r} "
                            f"lang={lang!r} reason={e}")
        return valid

    def _register_object(self, message, object_name, register_func, lang):
        """Generic method for registering a padacioso object.

        Args:
            message (Message): trigger for action
            object_name (str): type of entry to register
            register_func (callable): function to call for registration
            lang (str): standardized language of the registration

        Returns:
            bool: True if something was registered
        """
        file_name = message.data.get('file_name')
        samples = message.data.get("samples")
        name = message.data['name']

        LOG.debug('Registering Padacioso ' + object_name + ': ' + name)

        if (not file_name or not isfile(file_name)) and not samples:
            LOG.error('Could not find file ' + file_name)
            return False

        if not samples and isfile(file_name):
            with open(file_name) as f:
                samples = [line.strip() for line in f.readlines()]

        samples = self._valid_samples(samples, message.msg_type, name, lang)
        if not samples:  # §6.3 — reject only when nothing valid remains
            LOG.warning(f"rejecting {object_name} registration on "
                        f"{message.msg_type}: name={name!r} lang={lang!r} "
                        f"reason=no valid samples remain")
            return False

        register_func(name, samples)
        # the container was mutated; drop stale cached matches
        _calc_padacioso_intent.cache_clear()
        return True

    @staticmethod
    def _raw_samples(message: Message) -> List[str]:
        """The template lines as the author wrote them, prefixes included."""
        samples = message.data.get("samples")
        if samples:
            return list(samples)
        file_name = message.data.get("file_name")
        if file_name and isfile(file_name):
            with open(file_name) as f:
                return [line.strip() for line in f.readlines()]
        return []

    def register_intent(self, message):
        """Messagebus handler for registering intents.

        Args:
            message (Message): message triggering action
        """
        # ovos-workshop >= 9.3 dual-registers one logical intent under both
        # the legacy ``padatious:register_intent`` contract (name suffixed
        # ``.intent``) and the OVOS-INTENT-4 spec contract (suffix-less,
        # routed via handle_register_template). Collapse the alias to the
        # canonical name HERE, at registration time, so both wire messages
        # index a single engine entry instead of two matchable duplicates
        # (ovos-core#831). This plugin owns its own back-compat.
        message.data['name'] = _dealias_intent_name(message.data['name'])

        lang = message.data.get('lang', self.lang)
        lang = standardize_lang(lang)
        if lang in self.containers:
            # §8.1 replacement is implicit: the same name arriving again
            # (skill reload, or the OVOS-INTENT-4 dual-emit landing on both
            # wire contracts in either order) replaces the prior entry
            # instead of tripping the engine's re-registration guard
            name = message.data.get('name', "")
            if name and name in self.containers[lang].intent_samples:
                self.containers[lang].remove_intent(name)
            registered = self._register_object(
                message, 'intent', self.containers[lang].add_intent, lang)
            if registered:
                # §8.1 replacement is implicit: a re-registration of the same
                # canonical name replaces the prior manifest entry rather
                # than stacking a duplicate (mirrors handle_register_template).
                if message.data['name'] not in self.registered_intents:
                    self.registered_intents.append(message.data['name'])
                self._store_context_gate(message.data['name'], message.data)
                self._store_slot_blacklist(message.data['name'], message.data, lang)
                self._store_required_keywords(message.data['name'], message.data, lang)
                # the samples may have come from ``file_name``; the
                # container keeps the expanded (bare-name) lines, so the
                # types are read from the raw payload samples when present
                # and from the file otherwise
                self._store_slot_types(message.data['name'], message.data,
                                       self._raw_samples(message), lang)

    def register_entity(self, message):
        """Messagebus handler for registering entities.

        Args:
            message (Message): message triggering action
        """
        lang = message.data.get('lang', self.lang)
        lang = standardize_lang(lang)
        if lang in self.containers:
            # §8.1 replacement is implicit (see register_intent): the spec
            # twin of this registration may already have landed
            name = (message.data.get('name') or "").lower()
            if name and name in self.containers[lang].entity_samples:
                self.containers[lang].remove_entity(name)
                self.registered_entities = [
                    e for e in self.registered_entities
                    if (e.get("name") or "").lower() != name]
            if self._register_object(message, 'entity',
                                     self.containers[lang].add_entity, lang):
                self.registered_entities.append(message.data)

    # ------------------------------------------------------------------
    # OVOS-INTENT-4 bus handlers (consumed alongside the legacy topics)
    # ------------------------------------------------------------------
    def _warn_malformed(self, topic: str, data: Dict, reason: str):
        """§5.3 / §6.3 / §7.2 — log a malformed registration at WARN.

        fire-and-forget means this log is the producer's only debugging signal.
        """
        LOG.warning(
            f"rejecting malformed registration on {topic}: "
            f"skill_id={data.get('skill_id')!r} "
            f"intent_name={data.get('intent_name') or data.get('entity_name')!r} "
            f"lang={data.get('lang')!r} reason={reason}")

    def handle_register_template(self, message: Message):
        """OVOS-INTENT-4 §6 — register a template intent.

        Maps the spec payload (``skill_id`` + ``intent_name`` + ``samples`` +
        optional ``blacklist`` + ``required_keywords`` + ``lang``) onto the
        engine's namespaced ``add_intent`` call, reusing the legacy
        registration internals.
        """
        topic = SpecMessage.INTENT_REGISTER_TEMPLATE.value
        data = message.data
        skill_id = data.get("skill_id")
        intent_name = data.get("intent_name")
        samples = data.get("samples")
        if not samples:  # §6.3 malformed
            self._warn_malformed(topic, data, "missing or empty 'samples'")
            return
        if not intent_name or not skill_id:  # §3.2 identity required
            self._warn_malformed(topic, data, "missing 'skill_id' or 'intent_name'")
            return

        lang = standardize_lang(data.get("lang", self.lang))
        if lang not in self.containers:
            LOG.debug(f"ignoring template registration for unconfigured lang: {lang}")
            return

        name = self._internal_name(skill_id, intent_name)
        samples = self._valid_samples(samples, topic, name, lang)
        if not samples:  # §6.3 — reject only when nothing valid remains
            self._warn_malformed(topic, data, "no valid samples remain")
            return
        # §8.1 replacement is implicit: a re-registration replaces the prior
        # entry for THIS language only, other configured languages that
        # share the same canonical name (multi-lang skills registering
        # once per lang) must stay matchable
        self.__detach_intent(name, lang=lang)
        if name not in self.registered_intents:
            self.registered_intents.append(name)
        self._store_context_gate(name, data)
        self._store_slot_blacklist(name, data, lang)
        self._store_slot_types(name, data, samples, lang)
        try:
            self.containers[lang].add_intent(name, samples)
        except RuntimeError:
            if name not in self.containers[lang].intent_samples:
                raise

        blacklist = data.get("blacklist")
        if blacklist:  # §6.1 suppression phrases
            self.containers[lang].exclude_keywords(name, list(blacklist))
        self._store_required_keywords(name, data, lang)

    def handle_register_entity(self, message: Message):
        """OVOS-INTENT-4 §7 — register an entity value-set hint."""
        topic = SpecMessage.ENTITY_REGISTER.value
        data = message.data
        skill_id = data.get("skill_id")
        entity_name = data.get("entity_name")
        samples = data.get("samples")
        if not samples:  # §7.2 malformed
            self._warn_malformed(topic, data, "missing or empty 'samples'")
            return
        if not entity_name or not skill_id:
            self._warn_malformed(topic, data, "missing 'skill_id' or 'entity_name'")
            return

        lang = standardize_lang(data.get("lang", self.lang))
        if lang not in self.containers:
            LOG.debug(f"ignoring entity registration for unconfigured lang: {lang}")
            return

        name = self._internal_name(skill_id, entity_name)
        samples = self._valid_samples(samples, topic, name, lang)
        if not samples:  # §7.2 — reject only when nothing valid remains
            self._warn_malformed(topic, data, "no valid samples remain")
            return
        # §8.1 replacement is implicit
        self.__detach_entity(name, lang)
        self.registered_entities = [
            e for e in self.registered_entities
            if not (e.get("name") == name and e.get("lang") == lang)]
        self.registered_entities.append({"name": name, "lang": lang})
        self.containers[lang].add_entity(name, samples)

    def _intent_langs(self, message: Message) -> List[str]:
        """Resolve which container langs a deregister/enable/disable targets.

        §8.2 — when ``lang`` is omitted every registered language is affected.
        """
        lang = message.data.get("lang")
        if lang:
            lang = standardize_lang(lang)
            return [lang] if lang in self.containers else []
        return list(self.containers.keys())

    def _spec_target(self, message: Message, name_key: str, topic: str):
        """The engine-internal name a §8 message acts on, or None if incomplete.

        §3.2 makes the triple ``(skill_id, intent_name, lang)`` the identity of
        an intent, and §12 forbids acting on a payload that omits one of them.
        Without ``skill_id`` the composed name collapses to a bare
        ``intent_name``, which for a legacy registration is another skill's
        intent, so the message is rejected rather than resolved.
        """
        skill_id = message.data.get("skill_id")
        name = message.data.get(name_key)
        if not skill_id or not name:
            self._warn_malformed(topic, message.data,
                                 f"missing 'skill_id' or '{name_key}'")
            return None
        return self._internal_name(skill_id, name)

    def handle_deregister_intent(self, message: Message):
        """OVOS-INTENT-4 §8.2 — remove one intent (all langs if lang omitted)."""
        name = self._spec_target(message, "intent_name",
                                 SpecMessage.INTENT_DEREGISTER.value)
        if name is None:
            return
        self.__detach_intent(name)
        self._reset_disabled(name)

    def handle_deregister_entity(self, message: Message):
        """OVOS-INTENT-4 §8.3 — remove one entity (all langs if lang omitted)."""
        name = self._spec_target(message, "entity_name",
                                 SpecMessage.ENTITY_DEREGISTER.value)
        if name is None:
            return
        for lang in self._intent_langs(message):
            self.__detach_entity(name, lang)
        self.registered_entities = [
            e for e in self.registered_entities if e.get("name") != name]

    def handle_deregister_skill(self, message: Message):
        """OVOS-INTENT-4 §8.4 — remove everything owned by a skill_id."""
        skill_id = message.data.get("skill_id")
        if not skill_id:
            return
        prefix = skill_id + ":"
        for i in [i for i in self.registered_intents
                  if i == skill_id or i.startswith(prefix)]:
            self.__detach_intent(i)
            self._reset_disabled(i)
        for en in list(self.registered_entities):
            if en["name"] == skill_id or en["name"].startswith(prefix):
                self.__detach_entity(en["name"], en["lang"])
        self.registered_entities = [
            e for e in self.registered_entities
            if not (e["name"] == skill_id or e["name"].startswith(prefix))]

    def handle_disable_intent(self, message: Message):
        """OVOS-INTENT-4 §8.5 — suppress an intent for the message's session."""
        name = self._spec_target(message, "intent_name",
                                 SpecMessage.INTENT_DISABLE.value)
        if name is None:
            return
        session_id = resolve_session_id(message.context.get("session") or {})
        for lang in self._intent_langs(message):
            if name in self.containers[lang].intent_samples:
                self._disabled_intents.setdefault((session_id, lang), set()).add(name)

    def handle_enable_intent(self, message: Message):
        """OVOS-INTENT-4 §8.5 — re-arm what a disable on this session suppressed."""
        name = self._spec_target(message, "intent_name",
                                 SpecMessage.INTENT_ENABLE.value)
        if name is None:
            return
        session_id = resolve_session_id(message.context.get("session") or {})
        for lang in self._intent_langs(message):
            self._disabled_intents.get((session_id, lang), set()).discard(name)

    def _reset_disabled(self, name: str):
        """Forget every session's disable of an intent that was removed.

        OVOS-INTENT-4 §8.5 — a re-registration keeps the disabled state unless
        the producer deregisters first. A language that still holds the intent
        keeps its state.
        """
        for (_, lang), names in list(self._disabled_intents.items()):
            if name not in self.containers[lang].intent_samples:
                names.discard(name)

    def _disabled_for(self, session_id: str, lang: str) -> frozenset:
        """The intents that ``session_id`` must not match (OVOS-INTENT-4 §8.5).

        A disable under the default session is device-wide, because every
        session inherits the default registrations (§11.2).
        """
        return frozenset().union(
            *(self._disabled_intents.get((sid, lang), ())
              for sid in (DEFAULT_SESSION_ID, session_id)))

    def calc_intent(self, utterances: List[str], lang: str = None,
                    message: Optional[Message] = None) -> Optional[PadaciosoIntent]:
        """
        Get the best intent match for the given list of utterances. Utilizes a
        thread pool for overall faster execution. Note that this method is NOT
        compatible with Padacioso, but is compatible with Padacioso.
        @param utterances: list of string utterances to get an intent for
        @param lang: language of utterances
        @return:
        """
        if isinstance(utterances, str):
            utterances = [utterances]  # backwards compat when arg was a single string
        utterances = [u for u in utterances if len(u.split()) < self.max_words]
        if not utterances:
            LOG.error(f"utterance exceeds max size of {self.max_words} words, skipping padacioso match")
            return None

        lang = lang or self.lang

        lang = self._get_closest_lang(lang)
        if lang is None:  # no intents registered for this lang
            return None

        sess = SessionManager.get(message)
        # Session is not hashable, so it cannot be an lru_cache key. Pass the
        # blacklists it carries as frozensets (hashable) instead.
        blacklisted_intents = frozenset(sess.blacklisted_intents or [])
        blacklisted_skills = frozenset(sess.blacklisted_skills or [])
        disabled_intents = self._disabled_for(sess.session_id, lang)

        intent_container = self.containers.get(lang)
        ctx = sess.intent_context or {}
        # OVOS-CONTEXT-1 §7 — resolve context slot candidates ONCE per call,
        # across every declared slot of every registered intent for this lang,
        # and offer them to the matcher BEFORE it resolves competing regex
        # candidates: a value bound to an utterance token cannot be corrected
        # after the match (and the intent-selection tie-break above it) has
        # already run. Encoded as a hashable frozenset of
        # (owner_id, slot, value) so it can join the lru_cache key below.
        slot_context = frozenset(
            (name.split(":")[0], slot, str(value))
            for name, slots in intent_container.intent_slots.items()
            for slot, value in context_slot_candidates(
                ctx, list(slots), owner_id=name.split(":")[0]).items()
        ) if ctx else frozenset()
        # Invalidate the burst cache once per match call: registrations,
        # deregistrations and detaches all mutate the container
        # between calls, and a stale cache entry would keep a removed intent
        # matching. The intra-call burst (multiple ASR hypotheses below) still
        # benefits from the cache after this clear.
        _calc_padacioso_intent.cache_clear()
        typed = _typed_slot_map(message)
        intents = [_calc_padacioso_intent(utt, intent_container,
                                          blacklisted_intents, blacklisted_skills,
                                          slot_context, _listed_spans(typed, utt),
                                          disabled_intents)
                   for utt in utterances]
        intents = [i for i in intents if i is not None]
        # OVOS-CONTEXT-1 §6/§6.1 — drop candidates whose requires_context /
        # excludes_context gate is not satisfied by the live session context.
        # gate_satisfied handles §2 liveness, §3.1 scope and §4 decay.
        if self._intent_context_gates:
            gated = []
            for i in intents:
                gate = self._intent_context_gates.get(i.name)
                if gate is None:
                    gated.append(i)
                    continue
                requires, excludes = gate
                owner_id = i.name.split(":")[0]
                if gate_satisfied(ctx, requires, excludes, owner_id=owner_id):
                    gated.append(i)
                else:
                    LOG.debug(f"context gate rejected intent: {i.name}")
            intents = gated
        # select best
        if intents:
            best = max(intents, key=lambda k: k.conf)
            self._bind_typed_slots(best, typed, lang)
            self._apply_slot_context(best, ctx, lang)
            return best

    def _bind_typed_slots(self, intent: PadaciosoIntent,
                          typed: Dict[str, List[dict]], lang: str) -> None:
        """OVOS-INTENT-1 §5.6 — bind a typed placeholder where the map allows.

        The map says where a datum of a kind was found, and an engine MAY use
        it to constrain where ``{type:name}`` matches. The matcher already
        dropped every candidate whose typed slot shares no word with a listed
        span (``IntentContainer._slot_penalty``). This narrows the binding to
        the listed span, because a regex captures every word between its
        literals and a parser reads the datum: "set a timer for about twenty
        minutes" gives ``{number:amount}`` no reason to drop "about".

        An entry applies only to the candidate this match was made from
        (``intent.sent``, the raw utterance) and only where the span invariant
        ``utterance[start:end] == surface`` holds, since the entries are
        computed over every candidate and share one map. Absent or malformed
        map, unknown type, or no entry that fits: the binding is left exactly
        as the template made it, which is the §3.4 degrade this engine
        already shipped.

        ``Match.slots[name]`` stays the surface string (PIPELINE-1 §4.3); only
        which surface is bound changes.
        """
        declared = self.containers[lang].slot_types.get(intent.name)
        if not declared or not typed:
            return
        utterance = intent.sent or ""
        if not utterance:
            return

        def holds(entry):
            start, end = entry["span"]
            return utterance[start:end] == entry["surface"]

        matches = dict(intent.matches or {})
        used_entries: Dict[str, set] = {}
        for slot, type_name in declared.items():
            entries = [e for e in typed.get(type_name, []) if holds(e)]
            if not entries:
                continue
            bound = matches.get(slot)
            used = used_entries.setdefault(type_name, set())
            chosen = _closest_typed_entry(entries, utterance, bound, used=used)
            if chosen is None:
                continue
            used.add(id(chosen))
            if chosen["surface"] == bound:
                continue
            LOG.debug(f"Padacioso slot '{slot}' bound to the {type_name} span "
                      f"{chosen['surface']!r} rather than {bound!r} "
                      f"(INTENT-1 5.6)")
            matches[slot] = chosen["surface"]
        intent.matches = matches

    def _apply_slot_context(self, intent: PadaciosoIntent, ctx: Dict, lang: str):
        """OVOS-CONTEXT-1 §7 fill-in-the-gaps + OVOS-INTENT-2 §4.3 blacklist.

        The entity-typed-slot case (a bound value failing entity membership) is
        already corrected BEFORE matching, inside ``IntentContainer._match``
        (see ``slot_context`` threaded through ``calc_intent`` above). What
        remains here is: (1) unbind any slot the utterance filled with a
        blacklisted value (§4.3), and (2) fill any declared template slot that
        the winning match still leaves entirely unresolved (no sibling sample
        captured it at all) from live session context. A value the utterance
        itself produced always wins and is never overwritten.
        """
        slot_names = self.containers[lang].intent_slots.get(intent.name)
        if not slot_names:
            return
        # §4.3 — un-bind slots the utterance filled with a blacklisted value
        for slot, values in self._intent_slot_blacklists.get((lang, intent.name), {}).items():
            bound = intent.matches.get(slot)
            if bound is not None and self._value_blacklisted(str(bound), values):
                intent.matches.pop(slot, None)
        # §7 — fill any slot still unresolved from live context
        unresolved = [s for s in slot_names if not intent.matches.get(s)]
        if not unresolved:
            return
        owner_id = intent.name.split(":")[0]
        for slot, value in context_slot_candidates(
                ctx or {}, unresolved, owner_id=owner_id).items():
            if not intent.matches.get(slot):  # utterance value always wins
                intent.matches[slot] = value

    def _get_closest_lang(self, lang: str) -> Optional[str]:
        if self.containers:
            return closest_lang(lang, list(self.containers.keys()))
        return None

    def shutdown(self):
        self.bus.remove('padatious:register_intent', self.register_intent)
        self.bus.remove('padatious:register_entity', self.register_entity)
        self.bus.remove('detach_intent', self.handle_detach_intent)
        self.bus.remove('detach_skill', self.handle_detach_skill)
        self.bus.remove(SpecMessage.INTENT_REGISTER_TEMPLATE.value, self.handle_register_template)
        self.bus.remove(SpecMessage.ENTITY_REGISTER.value, self.handle_register_entity)
        self.bus.remove(SpecMessage.INTENT_DEREGISTER.value, self.handle_deregister_intent)
        self.bus.remove(SpecMessage.ENTITY_DEREGISTER.value, self.handle_deregister_entity)
        self.bus.remove(SpecMessage.SKILL_DEREGISTER.value, self.handle_deregister_skill)
        self.bus.remove(SpecMessage.INTENT_ENABLE.value, self.handle_enable_intent)
        self.bus.remove(SpecMessage.INTENT_DISABLE.value, self.handle_disable_intent)


def _typed_slot_map(message: Optional[Message]) -> Dict[str, List[dict]]:
    """The OVOS-INTENT-1 §5.6 typed-slot map the message carries.

    Types outside the registry are dropped. An absent map, or a malformed one
    (logged), reads as empty, which leaves every typed slot to the template.
    """
    raw = message.data.get("typed_slots") if message is not None else None
    if not isinstance(raw, dict) or not raw:
        return {}
    try:
        typed = drop_unregistered_typed_slots(raw)
        validate_typed_slots(typed)
    except MalformedTypedSlots as exc:
        LOG.warning(f"ignoring a malformed typed_slots map "
                    f"(INTENT-1 5.6): {exc}")
        return {}
    return typed


def _listed_spans(typed: Dict[str, List[dict]], utterance: str) -> frozenset:
    """``(type, start, end)`` of the map entries read from *utterance*.

    The map is computed over every candidate utterance, and an entry belongs
    to the one where ``utterance[start:end] == surface`` holds.
    """
    return frozenset((type_name, *entry["span"])
                     for type_name, entries in typed.items()
                     for entry in entries
                     if utterance[entry["span"][0]:entry["span"][1]] == entry["surface"])


def _closest_typed_entry(entries, utterance, bound, used=None):
    """The listed entry that best covers what the template bound.

    Overlap, not equality: the template's guess and the parser's span usually
    share most of their characters and disagree at an edge, which is the case
    worth correcting. With nothing bound, or nothing overlapping, no entry
    applies -- the map states readings in the order they occur and states no
    preference between them (OVOS-INTENT-1 §5.6).

    Args:
        entries: candidate entries for the slot's declared type.
        utterance: the utterance the spans were computed on.
        bound: the surface text the template already bound.
        used: optional set of entry ids already assigned to another slot of
            the same type; those entries are skipped so two slots of one type
            never collapse onto one entry.

    Returns:
        The best matching entry, or ``None`` when none applies.
    """
    ordered = sorted(entries, key=lambda e: (e["span"][0], e["span"][1]))
    used = used or set()
    if not bound:
        return None
    best, best_overlap = None, 0
    # The bound surface may come from the case-insensitive matcher while the
    # spans count code points of the original utterance. ``str.lower`` does
    # not keep length ("\u0130" lowercases to two code points), so search the
    # lowered string and map every hit back to original offsets before
    # comparing spans.
    lower, origin = [], []
    for i, ch in enumerate(utterance):
        folded = ch.lower()
        lower.append(folded)
        origin.extend([i] * len(folded))
    lower = "".join(lower)
    token = str(bound).lower()
    pos = lower.find(token)
    while pos != -1:
        start = origin[pos]
        end = origin[pos + len(token) - 1] + 1
        for entry in ordered:
            if id(entry) in used:
                continue
            lo, hi = entry["span"]
            overlap = min(end, hi) - max(start, lo)
            if overlap > best_overlap:
                best, best_overlap = entry, overlap
        pos = lower.find(token, pos + 1)
    return best


def _dealias_intent_name(name: Optional[str]) -> Optional[str]:
    """Fold the legacy ``<skill_id>:<file>.intent`` id onto the OVOS-INTENT-4
    canonical ``<skill_id>:<file>`` id.

    ovos-workshop >= 9.3 dual-registers one skill capability under both wire
    forms during the INTENT-4 migration (the legacy ``padatious:register_intent``
    contract and the spec ``ovos.intent.register.template`` contract, whose
    ``intent_name`` already has the ``.intent`` suffix stripped). This plugin
    folds that onto one canonical engine entry at REGISTRATION time (see
    ``PadaciosoPipeline.register_intent``/``handle_register_template``), so
    engine matches (``i["name"]``) are canonical by construction.

    This helper is also used to canonicalize session ``blacklisted_intents``
    entries, since old sessions/configs may still carry the legacy
    ``.intent``-suffixed id (ovos-core#831; OVOS-PIPELINE-1 §5.4).
    """
    if name and name.endswith(".intent"):
        return name[:-len(".intent")]
    return name


# Legacy `.intent`-suffixed blacklist entries are deprecated compat, not a
# stable contract. Warn once per distinct offending entry (not per utterance)
# so stale mycroft.conf/session config gets flagged without spamming the log.
_warned_legacy_blacklist_entries = set()


def _canonicalize_blacklist(blacklisted_intents: frozenset) -> frozenset:
    """Canonicalize legacy `.intent`-suffixed session blacklist entries.

    Sessions/config may still list intents by the legacy
    ``<skill_id>:<file>.intent`` id. Engine matches are canonical by
    construction (registration-time alias collapse), so the blacklist must be
    normalized to compare correctly. Logs a one-time deprecation warning per
    distinct legacy entry pointing at the canonical replacement.
    """
    canonical = set()
    for b in blacklisted_intents:
        c = _dealias_intent_name(b)
        canonical.add(c)
        if c != b and b not in _warned_legacy_blacklist_entries:
            _warned_legacy_blacklist_entries.add(b)
            LOG.warning(
                f"Session blacklisted_intents entry '{b}' uses the deprecated "
                f"legacy '.intent'-suffixed id; support for this alias will "
                f"be removed. Update mycroft.conf / session config to use the "
                f"canonical id '{c}' instead.")
    return frozenset(canonical)


@lru_cache(maxsize=128)  # covers burst of multiple ASR hypotheses without thrashing
def _calc_padacioso_intent(utt: str,
                           intent_container: FallbackIntentContainer,
                           blacklisted_intents: frozenset = frozenset(),
                           blacklisted_skills: frozenset = frozenset(),
                           slot_context: frozenset = frozenset(),
                           typed_spans: frozenset = frozenset(),
                           disabled_intents: frozenset = frozenset()) -> \
        Optional[PadaciosoIntent]:
    """
    Try to match an utterance to an intent in an intent_container

    The session blacklists, the OVOS-CONTEXT-1 §7 slot candidates and the
    intents disabled for the session (OVOS-INTENT-4 §8.5) are passed as
    hashable frozensets so this stays ``lru_cache``-able (Session is unhashable
    under ovos-bus-client>=2.4.0a1); a session with different live context
    therefore never reuses another session's cached match.
    @return: matched PadaciosoIntent
    """
    try:
        blacklisted_intents = _canonicalize_blacklist(blacklisted_intents)
        slot_context_map = {(owner, slot): value
                            for owner, slot, value in slot_context}
        # Matches are canonical by construction (registration-time alias
        # collapse, see PadaciosoPipeline.register_intent), so only the
        # blacklist needs canonicalizing here.
        intents = [i for i in intent_container.calc_intents(utt, slot_context_map,
                                                            typed_spans)
                   if i is not None
                   and i["name"] not in blacklisted_intents
                   and i["name"] not in disabled_intents
                   and i["name"].split(":")[0] not in blacklisted_skills]
        if len(intents) == 0:
            return None
        best_conf = max(x.get("conf", 0) for x in intents if x.get("name"))
        ties = [i for i in intents if i.get("conf", 0) == best_conf]
        if not ties:
            return None
        if len(ties) > 1:
            # same rule as IntentContainer.calc_intent: prefer the more
            # specific pattern, never the intent name
            ties.sort(key=intent_container._tie_key)
        intent = ties[0]
        intent.pop("_matched_regex", None)
        if "entities" in intent:
            intent["matches"] = intent.pop("entities")
        intent["sent"] = utt
        intent = PadaciosoIntent(**intent)
        intent.sent = utt
        return intent
    except Exception as e:
        LOG.error(e)
