import re
from typing import Any

from langchain_core.callbacks import CallbackManager
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult, LLMResult
from langchain_core.runnables import RunnableLambda
from pydantic import Field

CALL_COST = 0.001
FORCED_COST = 0.002


def usage(cost):
    """The reply metadata OpenRouter sends: tokens and the call's cost."""
    token_usage = {"prompt_tokens": 7, "completion_tokens": 3, "cost": cost}
    return {"token_usage": token_usage}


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
        def reply(messages, config):
            self.calls.append(messages)
            # A real model reports to the callbacks; the stub's lambda must too.
            manager = CallbackManager.configure(
                inheritable_callbacks=config["callbacks"]
            )
            run = manager.on_chat_model_start({}, [messages])[0]
            message = AIMessage(content="", response_metadata=usage(FORCED_COST))
            run.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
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
        content="",
        tool_calls=[{"name": name, "args": args or {}, "id": call_id}],
        response_metadata=usage(CALL_COST),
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


def screen_script(screen):
    """A model's whole screen of one application; the graph ends at the screen."""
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


class ByApplication(StubModel):
    """A model with one script per application, so parallel branches don't mix.

    It finds the application from the thread's first message, "Screen APP-5001.".
    A script item is a reply, or an exception to raise. `hook(application_id)` runs
    first on every call, for a test to watch or slow the model.
    """

    scripts: dict[str, Any] = Field(default_factory=dict)
    hook: Any = None

    def _generate(self, messages, *args, **kwargs):
        self.calls.append(messages)
        first = next(m for m in messages if isinstance(m, HumanMessage))
        application_id = re.search(r"APP-\d+", first.text).group()  # type: ignore[union-attr]
        if self.hook:
            self.hook(application_id)
        reply = next(self.scripts[application_id])
        if isinstance(reply, BaseException):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])


def by_application(scripts, hook=None):
    """A model that plays each application's script, in the order it is asked."""
    return ByApplication(
        messages=iter(()), scripts={k: iter(v) for k, v in scripts.items()}, hook=hook
    )
