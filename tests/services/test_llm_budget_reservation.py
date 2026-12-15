"""Tests unitaires de la r?servation du budget LLM."""

import pytest

from src.services.llm_service import BaseLLM, LLMError


class DummyLLM(BaseLLM):
    """LLM local simulant une g?n?ration, sans acc?s r?seau."""

    def __init__(self, max_calls=5, fail=False):
        super().__init__(max_calls=max_calls)
        self.fail = fail
        self.generated = 0

    def _complete(self, system, prompt, max_tokens):
        self.generated += 1

        if self.fail:
            raise RuntimeError("Erreur fournisseur simul?e")

        return "R?ponse simul?e"


def test_conditional_call_cannot_consume_reserved_initial_budget():
    llm = DummyLLM(max_calls=3)
    llm.reserve_initial_calls(3)

    with pytest.raises(LLMError, match="appels initiaux"):
        llm.complete("System", "Appel conditionnel", conditional=True)

    assert llm.calls == 0
    assert llm.reserved_calls == 3
    assert llm.generated == 0


def test_initial_calls_consume_reservations():
    llm = DummyLLM(max_calls=3)
    llm.reserve_initial_calls(2)

    assert llm.complete("System", "Initial 1") == "R?ponse simul?e"
    assert llm.reserved_calls == 1

    assert llm.complete("System", "Initial 2") == "R?ponse simul?e"
    assert llm.reserved_calls == 0

    with pytest.raises(LLMError, match="Aucun appel initial"):
        llm.complete("System", "Initial suppl?mentaire")

    assert llm.calls == 2
    assert llm.generated == 2


def test_failed_initial_call_consumes_call_and_reservation():
    llm = DummyLLM(max_calls=2, fail=True)
    llm.reserve_initial_calls(2)

    with pytest.raises(RuntimeError, match="Erreur fournisseur"):
        llm.complete("System", "Appel initial")

    assert llm.calls == 1
    assert llm.reserved_calls == 1
    assert llm.generated == 1


def test_reservation_cannot_exceed_remaining_budget():
    llm = DummyLLM(max_calls=2)

    with pytest.raises(LLMError, match="Budget LLM insuffisant"):
        llm.reserve_initial_calls(3)

    assert llm.calls == 0
    assert llm.reserved_calls == 0
    assert llm._reservation_active is False


def test_conditional_call_can_use_only_unreserved_budget():
    llm = DummyLLM(max_calls=3)
    llm.reserve_initial_calls(2)

    assert llm.complete(
        "System",
        "Appel conditionnel",
        conditional=True,
    ) == "R?ponse simul?e"

    assert llm.calls == 1
    assert llm.reserved_calls == 2

    assert llm.complete("System", "Appel initial") == "R?ponse simul?e"
    assert llm.reserved_calls == 1

    assert llm.complete("System", "Deuxi?me appel initial") == "R?ponse simul?e"
    assert llm.reserved_calls == 0
    assert llm.calls == 3


def test_negative_reservation_is_rejected():
    llm = DummyLLM(max_calls=3)

    with pytest.raises(LLMError, match="positif ou nul"):
        llm.reserve_initial_calls(-1)

    assert llm.reserved_calls == 0
    assert llm._reservation_active is False


def test_second_reservation_is_rejected():
    llm = DummyLLM(max_calls=4)
    llm.reserve_initial_calls(2)

    with pytest.raises(LLMError, match="d?j? active"):
        llm.reserve_initial_calls(1)

    assert llm.reserved_calls == 2
