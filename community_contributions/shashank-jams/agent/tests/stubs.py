from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import Field


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model.

    `forced` scripts what with_structured_output returns: a Screen, or an exception
    to raise. `calls` holds the messages of every model call.
    """

    forced: list[Any] = Field(default_factory=list)
    calls: list[Any] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.calls.append(messages)
        return super()._generate(messages, *args, **kwargs)

    def with_structured_output(self, schema, **kwargs):
        def reply(messages):
            self.calls.append(messages)
            item = self.forced.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        return RunnableLambda(reply)


class FailingModel(StubModel):
    def _generate(self, *args, **kwargs):
        raise RuntimeError("The model timed out")


def tool_call(name, args=None, call_id="1"):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args or {}, "id": call_id}]
    )


def stub(*replies, forced=()):
    return StubModel(messages=iter(replies), forced=list(forced))


ROLES = [
    {
        "title": "Engineer, Acme",
        "start": "2020-01",
        "end": "present",
        "kind": "full_time",
        "engineering": True,
        "ai_shipped": True,
    }
]


def counting(call_id="m"):
    """A count of months on which K1 and K2 both pass."""
    return tool_call("calculate_months", {"roles": ROLES}, call_id=call_id)


def screen_script(screen, rationale="Approved on C1 and C3.", release=True):
    """A model's whole screen of one application, ending in its final reply."""
    return [
        tool_call("get_screening_input", call_id="1"),
        tool_call("get_candidate_history", call_id="2"),
        tool_call(
            "read_sections",
            {"ids": ["rubric-5", "rubric-3", "rubric-4"]},
            call_id="3",
        ),
        counting(),
        tool_call("calculate_score", {"ratings": screen["ratings"]}, call_id="4"),
        tool_call("submit_screen", screen, call_id="5"),
        *([tool_call("release_decision", call_id="6")] if release else []),
        AIMessage(content=rationale),
    ]


class FlakyModel(StubModel):
    """A model whose first `failures` calls raise, as a provider timeout would."""

    failures: int = 0

    def _generate(self, messages, *args, **kwargs):
        if self.failures:
            self.failures -= 1
            raise RuntimeError("The model timed out")
        return super()._generate(messages, *args, **kwargs)


class InterruptedModel(StubModel):
    def _generate(self, *args, **kwargs):
        raise KeyboardInterrupt
