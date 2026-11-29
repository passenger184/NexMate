"""Offline tests for incremental answer delivery (x-style-desk-chat-ui).

Covers the two new seams without any network or model call:

- ``rag.generator``: the stream sink is consulted only by the answer leg's
  first pass; corrective retries stay buffered and mark a replacement, and
  egress is still checked before every provider call.
- ``service.main``: the ``/orchestrate`` streaming branch (triggered only by
  the server-constructed ``Accept: application/x-ndjson`` header) emits
  bounded NDJSON events — delta, one optional replace, final — plus
  ``read_request`` and ``error`` control events; the ``final`` event carries
  the exact buffered response payload.

Run: .venv/bin/python -m unittest tests.test_streaming -v
"""

import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ.setdefault("GENERATION_PROVIDER", "ollama")
os.environ.setdefault("GENERATION_MODEL", "test-model")

import json
import types
import unittest
from contextlib import contextmanager
from unittest import mock

from rag import generator, providers
from service import main as service_main

ENV = {"GENERATION_PROVIDER": "ollama", "GENERATION_MODEL": "test-model",
       "OLLAMA_BASE_URL": "http://ollama.invalid"}


def _chunk(piece):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(
        delta=types.SimpleNamespace(content=piece))])


def _buffered(text):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(
        message=types.SimpleNamespace(content=text))])


class _Sink:
    def __init__(self):
        self.pieces = []
        self.replaced = False

    def on_delta(self, piece):
        self.pieces.append(piece)

    def mark_replaced(self):
        self.replaced = True


@contextmanager
def sink_ctx(sink):
    token = generator._STREAM_SINK.set(sink)
    try:
        yield
    finally:
        generator._STREAM_SINK.reset(token)


class GeneratorStreamingTest(unittest.TestCase):
    """Only the flagged answer-leg call site consults the sink."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_streamable_completion_streams_to_sink_and_assembles(self):
        sink = _Sink()
        with mock.patch.object(
                providers, "completion",
                return_value=iter([_chunk("Hel"), _chunk("lo"),
                                   _chunk(" there")])) as comp, \
                mock.patch("rag.egress.check") as egress:
            with sink_ctx(sink):
                answer = generator._complete(
                    [{"role": "user", "content": "q"}], _streamable=True)
        self.assertEqual(answer, "Hello there")
        self.assertEqual(sink.pieces, ["Hel", "lo", " there"])
        self.assertIs(comp.call_args.kwargs.get("stream"), True)
        # The deny-by-default egress check still runs before the call.
        egress.assert_called()

    def test_no_sink_means_buffered_even_when_streamable(self):
        with mock.patch.object(providers, "completion",
                               return_value=_buffered("Answer [1].")) as comp, \
                mock.patch("rag.egress.check"):
            answer = generator._complete(
                [{"role": "user", "content": "q"}], _streamable=True)
        self.assertEqual(answer, "Answer [1].")
        # One provider call site serves both modes (NoSwitchingGuard):
        # buffered turns explicitly pass stream=False.
        self.assertIs(comp.call_args.kwargs.get("stream"), False)

    def test_unflagged_calls_never_stream_even_with_sink(self):
        sink = _Sink()
        with mock.patch.object(providers, "completion",
                               return_value=_buffered("ok")) as comp, \
                mock.patch("rag.egress.check"):
            with sink_ctx(sink):
                generator._complete([{"role": "user", "content": "q"}])
        self.assertIs(comp.call_args.kwargs.get("stream"), False)
        self.assertEqual(sink.pieces, [])


class GenerateAnswerStreamTest(unittest.TestCase):
    """A corrective rewrite replaces the streamed first pass as a whole."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _chunks(self):
        return [{"title": "t", "section": "s", "url_or_path": "u",
                 "source_type": "public_doc", "text": "ctx text here"}]

    def test_corrective_retry_marks_replacement(self):
        sink = _Sink()
        responses = iter([
            iter([_chunk("no citation answer")]),
            _buffered("Fixed answer [1]."),
        ])

        def completion_side(*args, **kwargs):
            return next(responses)

        with mock.patch.object(providers, "completion",
                               side_effect=completion_side), \
                mock.patch("rag.egress.check"), sink_ctx(sink):
            answer = generator.generate_answer("q", self._chunks())
        self.assertEqual(answer, "Fixed answer [1].")
        self.assertTrue(sink.replaced)
        self.assertEqual(sink.pieces, ["no citation answer"])

    def test_clean_first_pass_never_marks_replacement(self):
        sink = _Sink()
        with mock.patch.object(
                providers, "completion",
                return_value=iter([_chunk("Grounded [1].")])), \
                mock.patch("rag.egress.check"), sink_ctx(sink):
            answer = generator.generate_answer("q", self._chunks())
        self.assertEqual(answer, "Grounded [1].")
        self.assertFalse(sink.replaced)
        self.assertEqual(sink.pieces, ["Grounded [1]."])

    def test_empty_retrieval_returns_decline_without_streaming(self):
        sink = _Sink()
        with mock.patch.object(providers, "completion",
                               side_effect=AssertionError("no call expected")), \
                sink_ctx(sink):
            answer = generator.generate_answer("q", [])
        self.assertIn("confident answer", answer)
        self.assertEqual(sink.pieces, [])


class ServiceStreamTest(unittest.TestCase):
    """The /orchestrate streaming branch emits bounded NDJSON events."""

    def _req(self, **kwargs):
        return service_main.OrchestrateRequest(question="hello", **kwargs)

    @staticmethod
    def _result():
        return {"answer": "Answer [1].",
                "sources": [{"title": "t", "section": "s", "url_or_path": "u"}],
                "confidence": "high", "route": "rag", "route_how": "classifier"}

    def _run(self, req, handle):
        with mock.patch.object(service_main.orchestrator, "handle_question",
                               side_effect=handle), \
                mock.patch.object(service_main.orchestrator,
                                  "unavailable_versions",
                                  return_value={"status": "unavailable"}), \
                mock.patch.object(service_main.orchestrator,
                                  "get_instance_versions",
                                  return_value={"status": "unavailable"}):
            lines = list(service_main._stream_events(
                req, "req001", 0.0, is_attributed=True, history=[],
                conversation_id=None, search_question="hello", condensed=None))
        return [json.loads(line) for line in lines]

    def test_deltas_then_final(self):
        def handle(*args, **kwargs):
            sink = generator._STREAM_SINK.get()
            sink.on_delta("Hel")
            sink.on_delta("lo [1].")
            return self._result()

        events = self._run(self._req(mode="employee"), handle)
        self.assertEqual([e["kind"] for e in events],
                         ["delta", "delta", "final"])
        self.assertEqual(events[0]["text"], "Hel")
        self.assertEqual(events[-1]["answer"], "Answer [1].")
        self.assertEqual(events[-1]["route"], "rag")
        self.assertEqual(events[-1]["mode"], "employee")
        self.assertIsNone(events[-1]["conversation_id"])

    def test_final_event_carries_write_intent_when_offered(self):
        intent = {"schema_version": 1, "action": "create", "doctype": "Customer",
                  "docname": None, "fields": {"customer_name": "Acme"},
                  "reason": "create the customer", "confidence": 0.9}

        def handle(*args, **kwargs):
            result = self._result()
            result["write_intent"] = dict(intent)
            return result

        events = self._run(
            self._req(mode="employee",
                      write_scope={"schema_version": 1, "policy_version": "x"}),
            handle)
        self.assertEqual(events[-1]["write_intent"], intent)
        self.assertNotIn("write_proposal", events[-1])

    def test_final_event_has_null_intent_when_absent(self):
        events = self._run(self._req(mode="employee"), lambda *a, **k: self._result())
        self.assertIsNone(events[-1]["write_intent"])

    def test_replace_emitted_when_generation_rewrote(self):
        def handle(*args, **kwargs):
            sink = generator._STREAM_SINK.get()
            sink.on_delta("draft no cite")
            sink.mark_replaced()
            return self._result()

        events = self._run(self._req(mode="employee"), handle)
        self.assertEqual([e["kind"] for e in events],
                         ["delta", "replace", "final"])
        self.assertEqual(events[1]["text"], "Answer [1].")
        self.assertEqual(events[-1]["answer"], "Answer [1].")

    def test_read_request_control_event(self):
        def handle(*args, **kwargs):
            return {"_read_request": {"operation": "list",
                                      "doctype": "Customer"}}

        events = self._run(self._req(mode="employee"), handle)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "read_request")
        self.assertEqual(events[0]["read_request"]["doctype"], "Customer")

    def test_pipeline_failure_emits_single_error_event(self):
        def handle(*args, **kwargs):
            raise RuntimeError("generation down")

        events = self._run(self._req(mode="employee"), handle)
        self.assertEqual([e["kind"] for e in events], ["error"])
        self.assertNotIn("generation down", json.dumps(events))

    def test_stream_bound_exceeded_emits_error_event(self):
        def handle(*args, **kwargs):
            sink = generator._STREAM_SINK.get()
            for _ in range(service_main.MAX_STREAM_DELTAS + 1):
                sink.on_delta("x")
            return self._result()

        events = self._run(self._req(mode="employee"), handle)
        kinds = [e["kind"] for e in events]
        # Inference-side bound breach: deltas up to the bound, then an error
        # event and no final — the gateway retries the turn buffered.
        self.assertEqual(kinds[-1], "error")
        self.assertNotIn("final", kinds)
        self.assertLessEqual(kinds.count("delta"), service_main.MAX_STREAM_DELTAS)

    def test_wants_stream_is_header_only(self):
        class FakeRequest:
            def __init__(self, accept):
                self.headers = {"accept": accept} if accept else {}

        self.assertTrue(service_main._wants_stream(
            FakeRequest("application/x-ndjson")))
        self.assertTrue(service_main._wants_stream(
            FakeRequest("text/html, application/x-ndjson")))
        self.assertFalse(service_main._wants_stream(
            FakeRequest("application/json")))
        self.assertFalse(service_main._wants_stream(FakeRequest(None)))

    def test_ndjson_lines_are_json_objects(self):
        line = service_main._ndjson_line({"kind": "delta", "text": "x"})
        self.assertTrue(line.endswith(b"\n"))
        self.assertEqual(json.loads(line), {"kind": "delta", "text": "x"})


if __name__ == "__main__":
    unittest.main()
