"""Safety rules with manual re-arm: the target stays held until someone re-arms it.

A safety rule with manual_rearm keeps the targets it took over after its
conditions stopped matching (smoke detector back to off): no other rule wins
them. Re-arming (panel, service, button entity) hands them back to the other
rules; it is refused while the rule's conditions still match. The latched
targets survive a restart.

Mixin of RulesCoordinator: it uses the coordinator's attributes."""
from __future__ import annotations

import logging

from .const import LOG_EVENT_RULE, LOG_EVENT_STATUS, SAFETY_LATCH_KEY
from .models import Rule, RuleMatch

# Same logger as the coordinator: the split does not change the log names
_LOGGER = logging.getLogger(__package__ + ".coordinator")


class LatchMixin:
    """Safety rules with manual re-arm (latched targets)."""

    @property
    def latched(self) -> dict[str, str]:
        """Latched targets: target id -> id of the safety rule holding it."""
        return self._safety_latched

    def _restore_latches(self) -> None:
        """Targets held by a re-arm safety rule stay held across a restart."""
        stored = self.storage._data.get(SAFETY_LATCH_KEY)
        self._safety_latched = {
            target_id: rule_id for target_id, rule_id in stored.items()
            if isinstance(rule_id, str)
        } if isinstance(stored, dict) else {}
        if self._safety_latched:
            _LOGGER.warning(
                "Startup: held by a safety rule until re-armed: %s",
                ", ".join(self._safety_latched),
            )

    def _persist_latches(self) -> None:
        """Write the latches into the store (debounced save) when changed."""
        data = self.storage._data
        if (data.get(SAFETY_LATCH_KEY) or {}) == self._safety_latched:
            return
        data[SAFETY_LATCH_KEY] = dict(self._safety_latched)
        self.storage.schedule_save()

    def _forget_latches_except(self, keep: set[str]) -> None:
        """Drop the latches of targets that no longer exist."""
        for target_id in set(self._safety_latched) - keep:
            self._safety_latched.pop(target_id)
        self._persist_latches()

    def _latch_rule(self, rule_id: str, target_id: str) -> Rule | None:
        """The rule when it can (still) hold the target.

        It must be an enabled safety rule with manual re-arm that applies to
        the target.
        """
        rule = self.storage.rules.get(rule_id)
        if rule is None or not (rule.enabled and rule.safety and rule.manual_rearm):
            return None
        return rule if self.engine.rule_applies_to(rule, target_id) else None

    def _outranks(self, rule_id: str, other_id: str) -> bool:
        """Whether rule_id wins over other_id (engine order: priority, then id)."""
        rule, other = self.storage.rules.get(rule_id), self.storage.rules.get(other_id)
        if rule is None or other is None:
            return False
        return (-rule.priority, rule.id) < (-other.priority, other.id)

    def _apply_safety_latch(
        self, target_id: str, match: RuleMatch | None, in_grace: bool = False
    ) -> tuple[RuleMatch | None, bool]:
        """Latch / keep a latched target on its safety rule.

        Returns the result to use for the target and whether a re-arm must be
        refused now (the latching rule's conditions still match). No new
        latch during the startup grace period (sensor states not settled);
        a latch restored from the store is kept.
        """
        latched = self._safety_latched
        held = latched.get(target_id)
        winner = match.rule_id if match is not None and match.safety else None
        if not in_grace and winner and winner != held \
                and self._latch_rule(winner, target_id) is not None \
                and (held is None or self._outranks(winner, held)):
            latched[target_id] = winner
            _LOGGER.warning("[%s] Held by safety rule '%s' until re-armed", target_id, match.rule_name)
            self._log(LOG_EVENT_RULE, target_id,
                      f"Held by safety rule {match.rule_name} (manual re-arm)",
                      {"key": "safety_latched", "rule_id": winner, "rule_name": match.rule_name})
            self._persist_latches()
            return match, True
        if held is None:
            return match, False
        rule = self._latch_rule(held, target_id)
        if rule is None:
            # Rule deleted, disabled, no longer a re-arm safety rule or no
            # longer applying to the target
            latched.pop(target_id, None)
            _LOGGER.info("[%s] Safety latch of rule %s dropped (rule changed)", target_id, held)
            self._log(LOG_EVENT_STATUS, target_id, f"Safety latch of {held} dropped (rule changed)",
                      {"key": "safety_latch_dropped", "rule_id": held})
            self._persist_latches()
            return match, False
        if winner == held:
            return match, True
        if winner and self._outranks(winner, held):
            # A stronger safety rule keeps the hand
            return match, False
        return RuleMatch(rule_id=rule.id, rule_name=rule.name, safety=True), False

    def rearm(self, target_ids: list[str] | None = None) -> dict[str, list[str]]:
        """Re-arm latched targets (all when target_ids is None).

        A target whose latching rule still matches is refused.
        """
        latched = self._safety_latched
        targets = list(latched) if target_ids is None else [t for t in target_ids if t in latched]
        live = self.get_live_targets()
        done: list[str] = []
        refused: list[str] = []
        for target_id in targets:
            rule_id = latched[target_id]
            rule = self.storage.rules.get(rule_id)
            name = rule.name if rule else rule_id
            if live.get(target_id, {}).get("rearm_blocked"):
                refused.append(target_id)
                self._log(LOG_EVENT_STATUS, target_id, f"Re-arm refused: {name} still active",
                          {"key": "safety_rearm_refused", "rule_id": rule_id, "rule_name": name})
                continue
            latched.pop(target_id)
            # Shown until the next (debounced) update
            if target_id in live:
                live[target_id]["safety_latched"] = None
            done.append(target_id)
            _LOGGER.info("[%s] Re-armed (safety rule '%s')", target_id, name)
            self._log(LOG_EVENT_STATUS, target_id, f"Re-armed ({name})",
                      {"key": "safety_rearmed", "rule_id": rule_id, "rule_name": name})
        if done:
            self._persist_latches()
            self._schedule_refresh()
        return {"rearmed": done, "refused": refused}
