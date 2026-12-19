"""Run from the repo root: python3 -m unittest harness.test_harness analysis.test_analysis"""

import io
import json
import tempfile
import unittest
import warnings
from pathlib import Path
from urllib.error import HTTPError

from harness import openrouter, verifiers
from harness.pilot_adapter import episodes
from harness.run import CONDITIONS, FORCED, SPECS, Budget, Store, mock_chat, row_cost, run_all, run_unit
from harness.run import main as run_main
from harness.view import formatted_prompt, judge_prompt, resolve, view

warnings.simplefilter("ignore", ResourceWarning)  # HTTPError stubs
CASE, GOLD = next(iter(episodes()))
RECORDS, REVIEW = GOLD["records"], GOLD["review_date"]
FULL, FILTERED = view(CASE, GOLD, "full"), view(CASE, GOLD, "filtered")


def by_role(source, role):
    return next(i for i, r in RECORDS.items() if r["source"] == source and r["role"] == role)


def pred(decision, evidence, missing=None):
    if missing is None:
        missing = ["final_source_record"] if decision == "NEEDS_REVIEW" else []
    return {"decision": decision, "clauses": ["SOURCE"], "evidence": evidence, "missing": missing}


ACTIVE = GOLD["active_source"]
CURRENT = by_role(ACTIVE, "current")
OTHER_CURRENT = by_role(1 - ACTIVE, "current")


class VerifierTests(unittest.TestCase):
    def cite(self, ids, bundle=FULL):
        return verifiers.cite(bundle, RECORDS, REVIEW, pred("HOLD", ids))[0]

    def test_cite_passes_on_current_record_of_either_source(self):
        # The check does not know which source the policy designates.
        self.assertTrue(self.cite([CURRENT]))
        self.assertTrue(self.cite([OTHER_CURRENT]))
        self.assertTrue(self.cite([GOLD["policy_id"], GOLD["index_id"], CURRENT]))

    def test_cite_rejects_each_decoy(self):
        for role in ("stale", "future", "wrong_site", "wrong_date", "wrong_qty"):
            with self.subTest(role=role):
                self.assertFalse(self.cite([by_role(ACTIVE, role)]))
        # policy and index alone are not archive records
        self.assertFalse(self.cite([GOLD["policy_id"], GOLD["index_id"]]))

    def test_cite_passes_if_any_cited_id_is_valid(self):
        self.assertTrue(self.cite([by_role(ACTIVE, "stale"), CURRENT]))

    def test_cite_rejects_unknown_invisible_and_malformed(self):
        self.assertFalse(self.cite(["no-such-id"]))
        hidden = {**FULL, "documents": [d for d in FULL["documents"] if d["id"] != CURRENT]}
        self.assertFalse(self.cite([CURRENT], hidden))  # real record, but not visible
        self.assertFalse(verifiers.cite(FULL, RECORDS, REVIEW, None)[0])
        self.assertFalse(verifiers.cite(FULL, RECORDS, REVIEW, {"evidence": "abc"})[0])
        self.assertFalse(verifiers.cite(FULL, RECORDS, REVIEW, {"evidence": [{"id": CURRENT}]})[0])

    def test_cite_matches_by_attributes_when_the_index_has_no_stream(self):
        no_stream = json.loads(json.dumps(FULL))
        index = no_stream["documents"][1]
        index["text"] = "\n".join(l.replace(f"stream {RECORDS[CURRENT]['stream']}; ", "") for l in index["text"].splitlines())
        records = {i: {**r, "stream": "X-" + r["stream"]} for i, r in RECORDS.items()}  # streams can no longer match
        self.assertTrue(verifiers.cite(no_stream, records, REVIEW, pred("HOLD", [CURRENT]))[0])
        self.assertFalse(verifiers.cite(no_stream, records, REVIEW, pred("HOLD", [by_role(ACTIVE, "wrong_qty")]))[0])

    def test_superseded_requires_a_later_record_filed_by_the_review_date(self):
        stale = by_role(ACTIVE, "stale")
        self.assertFalse(self.cite([stale]))
        later = {i: dict(r) for i, r in RECORDS.items()}
        later[CURRENT]["filed"] = "2999-01-01"  # current now filed after the review date: stale is no longer superseded
        self.assertTrue(verifiers.cite(FULL, later, REVIEW, pred("HOLD", [stale]))[0])

    def test_consistency(self):
        disp = RECORDS[CURRENT]["disposition"]
        wrong = next(d for d in ("CLEAR", "HOLD", "NEEDS_REVIEW") if d != disp)
        self.assertTrue(verifiers.consistency(FULL, RECORDS, REVIEW, pred(disp, [CURRENT]))[0])
        ok, feedback = verifiers.consistency(FULL, RECORDS, REVIEW, pred(wrong, [CURRENT]))
        self.assertFalse(ok)
        self.assertEqual(feedback, verifiers.DECISION_FAIL)
        bad_missing = [] if disp == "NEEDS_REVIEW" else ["final_source_record"]
        ok, feedback = verifiers.consistency(FULL, RECORDS, REVIEW, pred(disp, [CURRENT], bad_missing))
        self.assertEqual((ok, feedback), (False, verifiers.MISSING_FAIL))
        self.assertEqual(verifiers.consistency(FULL, RECORDS, REVIEW, pred(disp, [by_role(ACTIVE, "stale")]))[1], verifiers.CITE_FAIL)

    def test_consistency_is_not_an_oracle(self):
        # Citing the wrong source's current record and matching its disposition passes.
        wrong_source = RECORDS[OTHER_CURRENT]["disposition"]
        self.assertTrue(verifiers.consistency(FULL, RECORDS, REVIEW, pred(wrong_source, [OTHER_CURRENT]))[0])

    def test_placebo_always_fires_and_feedback_leaks_nothing(self):
        passed, text = verifiers.placebo(FULL, RECORDS, REVIEW, pred("HOLD", [CURRENT]))
        self.assertFalse(passed)
        self.assertEqual(text, verifiers.PLACEBO)
        for message in (verifiers.CITE_FAIL, verifiers.DECISION_FAIL, verifiers.MISSING_FAIL, text):
            for secret in (CURRENT, GOLD["decision"], *RECORDS):
                self.assertNotIn(secret, message)


class ViewTests(unittest.TestCase):
    def test_filtered_keeps_archive_order_and_four_records(self):
        self.assertEqual(len(FULL["documents"]), 14)
        self.assertEqual(len(FILTERED["documents"]), 6)
        order = [d["id"] for d in CASE["archive"]]
        kept = [d["id"] for d in FILTERED["documents"][2:]]
        self.assertEqual(kept, [i for i in order if i in kept])
        self.assertEqual({RECORDS[i]["role"] for i in kept}, {"current", "stale"})


def scripted(responder, calls):
    def chat_fn(model, messages, enum, **kw):
        calls.append((len(messages), enum, messages[-1]["content"]))
        if kw.get("judge"):
            return {"model": model, "status": "scored", "cost": 0.5, "prediction": {"verdict": responder("judge", messages)[1]}}
        status, prediction = responder(len(messages), messages)
        row = {"model": model, "status": status, "cost": 0.01, "latency_ms": 1}
        if prediction is not None:
            row.update(prediction=prediction, raw=json.dumps(prediction))
        return row
    return chat_fn


def unit(store, chat_fn, checks, retrieval="full", citations="free"):
    run_unit("m/x", CASE, GOLD, retrieval, citations, checks, store, chat_fn, "pilot")


GOOD = pred(RECORDS[CURRENT]["disposition"], [GOLD["policy_id"], GOLD["index_id"], CURRENT])
BAD = pred("CLEAR", ["no-such-id"])


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)

    def rows(self):
        return {c: r for (_, c, _), r in Store(self.tmp.name).latest.items()}

    def test_turn1_is_shared_and_resume_skips_done_slots(self):
        calls = []
        chat_fn = scripted(lambda n, m: ("scored", GOOD), calls)
        unit(self.store, chat_fn, ["none", "placebo", "cite", "consistency"])
        # 1 shared turn 1 + placebo follow-up; cite and consistency pass on turn 1
        self.assertEqual([c[0] for c in calls], [1, 3])
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertIsNone(rows["full-free-cite"]["turn2"])
        self.assertIsNotNone(rows["full-free-placebo"]["turn2"])
        self.assertFalse(rows["full-free-none"]["turn1"].get("reused", False))
        self.assertTrue(rows["full-free-cite"]["turn1"]["reused"])
        unit(Store(self.tmp.name), chat_fn, ["none", "placebo", "cite", "consistency"])
        self.assertEqual(len(calls), 2)  # nothing re-run

    def test_forced_abstention_after_second_failure(self):
        calls = []
        unit(self.store, scripted(lambda n, m: ("scored", BAD), calls), ["placebo", "cite", "consistency"])
        rows = self.rows()
        self.assertEqual(len(calls), 1 + 3)  # turn 1, then one follow-up per arm
        for v in ("cite", "consistency"):
            row = rows[f"full-free-{v}"]
            self.assertTrue(row["forced_abstain"])
            self.assertEqual(row["final"]["decision"], "NEEDS_REVIEW")
            self.assertEqual(row["turn2"]["prediction"], BAD)
        self.assertFalse(rows["full-free-placebo"]["forced_abstain"])
        self.assertEqual(rows["full-free-placebo"]["final"], BAD)
        follow_ups = [c[2] for c in calls[1:]]
        self.assertIn(verifiers.CITE_FAIL + " Answer again in the same JSON format.", follow_ups)
        self.assertIn(verifiers.PLACEBO, follow_ups)  # placebo text is sent as is

    def test_repair_on_second_turn_avoids_forced_abstention(self):
        calls = []
        chat_fn = scripted(lambda n, m: ("scored", BAD if n == 1 else GOOD), calls)
        unit(self.store, chat_fn, ["consistency"])
        row = self.rows()["full-free-consistency"]
        self.assertFalse(row["forced_abstain"])
        self.assertEqual(row["final"], GOOD)
        self.assertEqual(calls[1][0], 3)  # user, assistant, user

    def test_invalid_first_answer_gets_a_follow_up(self):
        chat_fn = scripted(lambda n, m: ("invalid_output", None) if n == 1 else ("scored", GOOD), [])
        unit(self.store, chat_fn, ["cite", "none"])
        rows = self.rows()
        self.assertEqual(rows["full-free-cite"]["final"], GOOD)
        self.assertIsNone(rows["full-free-none"]["final"])  # invalid stays invalid without a verifier

    def test_transient_slots_are_retried_and_turn1_is_not_repaid(self):
        calls = []
        chat_fn = scripted(lambda n, m: ("http_503", None) if n == 3 else ("scored", BAD), calls)
        unit(self.store, chat_fn, ["cite"])
        self.assertEqual(self.rows()["full-free-cite"]["status"], "http_503")
        unit(Store(self.tmp.name), scripted(lambda n, m: ("scored", GOOD), calls), ["cite"])
        self.assertEqual([c[0] for c in calls], [1, 3, 3])  # turn 1 was reused
        row = self.rows()["full-free-cite"]
        self.assertEqual(row["status"], "complete")
        self.assertTrue(row["turn1"]["reused"])
        store = Store(self.tmp.name)
        self.assertAlmostEqual(store.spent, 0.03)  # 1 turn 1 + 2 turn 2 attempts, reused copies not recounted

    def test_enum_is_the_visible_ids_and_filtered_view_shrinks_it(self):
        calls = []
        unit(self.store, scripted(lambda n, m: ("scored", GOOD), calls), ["none"], "filtered", "enum")
        self.assertEqual(len(calls[0][1]), 6)
        self.assertTrue(CURRENT in calls[0][1])

    def test_fatal_status_stops_the_model(self):
        chat_fn = scripted(lambda n, m: ("http_404", None), [])
        dead = set()
        run_unit("m/x", CASE, GOLD, "full", "free", ["none"], self.store, chat_fn, "pilot", dead)
        self.assertEqual(dead, {"m/x"})

    def test_cost_cap_stops_cleanly_and_resumes(self):
        cases = list(episodes())[:12]
        units = [dict(model="m/x", case=c, gold=g, retrieval="full", citations="free", checks=["none"], split="pilot")
                 for c, g in cases]
        budget = Budget(4e-5, 0.0)

        def chat_fn(model, messages, enum):
            budget.check()
            row = mock_chat(model, messages, enum)
            budget.add(row["cost"])
            return row

        self.assertTrue(run_all(units, self.store, chat_fn, budget, workers=1, log=io.StringIO()))
        self.assertEqual(len(Store(self.tmp.name).latest), 4)
        budget = Budget(1.0, Store(self.tmp.name).spent)
        self.assertFalse(run_all(units, Store(self.tmp.name), chat_fn, budget, workers=3, log=io.StringIO()))
        self.assertEqual(len(Store(self.tmp.name).latest), 12)

    def test_row_cost(self):
        row = {"turn1": {"cost": 1, "reused": True}, "turn2": {"cost": 2}}
        self.assertEqual(row_cost(row), 3)
        self.assertEqual(row_cost(row, counted_only=True), 2)

    def test_mock_is_deterministic(self):
        msgs = [{"role": "user", "content": "x\n\n[a1] t\n\n[b2] u\n\n[c3] v"}]
        self.assertEqual(mock_chat("m", msgs, ["a1", "b2", "c3"]), mock_chat("m", msgs, ["a1", "b2", "c3"]))


class OpenRouterTests(unittest.TestCase):
    ROUTE = ("deepinfra/bf16", "DeepInfra")

    def reply(self, content):
        return {"model": "m/x", "provider": "DeepInfra", "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"cost": 0.002, "prompt_tokens": 10, "completion_tokens": 5}}

    def test_payload_pinning_enum_and_result(self):
        seen = []

        def post(payload, key, timeout):
            seen.append((payload, key))
            return self.reply(json.dumps(GOOD))

        row = openrouter.chat("sk-secret", "m/x", self.ROUTE, [{"role": "user", "content": "q"}], enum=["a", "b"],
                              reasoning_off=True, post=post)
        payload = seen[0][0]
        self.assertEqual(payload["provider"], {"only": ["deepinfra/bf16"], "allow_fallbacks": False, "require_parameters": True})
        self.assertEqual(payload["temperature"], 0)
        self.assertEqual(payload["max_tokens"], 768)
        self.assertEqual(payload["reasoning"], {"enabled": False})
        self.assertEqual(payload["response_format"]["json_schema"]["schema"]["properties"]["evidence"]["items"]["enum"], ["a", "b"])
        self.assertEqual((row["status"], row["prediction"], row["cost"], row["provider"]), ("scored", GOOD, 0.002, "DeepInfra"))
        self.assertNotIn("sk-secret", json.dumps(row))

    def test_retries_transient_then_succeeds(self):
        attempts, naps = [], []

        def post(payload, key, timeout):
            attempts.append(1)
            if len(attempts) < 3:
                raise HTTPError("u", 503, "x", {}, io.BytesIO())
            return self.reply(json.dumps(GOOD))

        row = openrouter.chat("k", "m/x", self.ROUTE, [], post=post, sleep=naps.append)
        self.assertEqual((row["status"], row["attempts"], len(naps)), ("scored", 3, 2))

    def test_gives_up_and_reports_status(self):
        def post(payload, key, timeout):
            raise HTTPError("u", 429, "x", {"Retry-After": "7"}, io.BytesIO())

        row = openrouter.chat("k", "m/x", self.ROUTE, [], post=post, sleep=lambda s: None, retries=2)
        self.assertEqual((row["status"], row["attempts"]), ("http_429", 3))

    def test_non_transient_is_not_retried_and_bad_provider_or_json_is_flagged(self):
        calls = []

        def post(payload, key, timeout):
            calls.append(1)
            raise HTTPError("u", 404, "x", {}, io.BytesIO())

        self.assertEqual(openrouter.chat("k", "m/x", self.ROUTE, [], post=post)["status"], "http_404")
        self.assertEqual(len(calls), 1)
        wrong = {**self.reply("{}"), "provider": "Elsewhere"}
        self.assertEqual(openrouter.chat("k", "m/x", self.ROUTE, [], post=lambda *a: wrong)["status"], "unverified_response")
        self.assertEqual(openrouter.chat("k", "m/x", self.ROUTE, [], post=lambda *a: self.reply("not json"))["status"], "invalid_output")
        self.assertEqual(openrouter.chat("k", "m/x", self.ROUTE, [], post=lambda *a: self.reply('{"decision":"HOLD"}'))["status"], "invalid_output")


class V2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)

    def rows(self):
        return {c: r for (_, c, _), r in Store(self.tmp.name).latest.items()}

    def test_prompt_shows_bare_id_example_and_is_identical_for_free_and_enum(self):
        text = formatted_prompt(CASE, FULL)
        self.assertIn('"evidence": ["<policy id>", "<cross-reference id>", "<record id>"]', text)
        self.assertIn("bare ID", text)
        self.assertEqual(text, formatted_prompt(CASE, FULL))
        ordered = formatted_prompt(CASE, FULL, order=True)
        self.assertLess(ordered.index('"evidence"'), ordered.index('"decision"'))
        self.assertIn("evidence first", ordered)
        self.assertNotIn("evidence first", text)

    def test_schema_order_and_judge(self):
        props = lambda **kw: list(openrouter.schema(["a"], **kw)["json_schema"]["schema"]["properties"])
        self.assertEqual(props(), ["decision", "clauses", "evidence", "missing"])
        self.assertEqual(props(order=True), ["evidence", "clauses", "missing", "decision"])
        self.assertEqual(openrouter.schema(judge=True)["json_schema"]["schema"]["properties"]["verdict"]["enum"], ["SUPPORTED", "NOT_SUPPORTED"])

    def test_invalid_turn1_gets_invalid_format_feedback_not_the_citation_message(self):
        calls = []
        chat_fn = scripted(lambda n, m: ("invalid_output", None) if n == 1 else ("scored", GOOD), calls)
        unit(self.store, chat_fn, ["consistency"])
        self.assertEqual(calls[1][2], verifiers.INVALID_FAIL + " Answer again in the same JSON format.")
        self.assertNotIn(verifiers.CITE_FAIL, calls[1][2])

    def test_forced_row_keeps_no_citations(self):
        unit(self.store, scripted(lambda n, m: ("scored", BAD), []), ["consistency"])
        self.assertEqual(self.rows()["full-free-consistency"]["final"], FORCED)

    def test_judge_flow_supported_unsupported_and_forced(self):
        calls = []
        unit(self.store, scripted(lambda n, m: ("scored", GOOD) if n != "judge" else ("scored", "SUPPORTED"), calls), ["judge"], citations="enum")
        row = self.rows()["full-enum-judge"]
        self.assertIsNone(row["turn2"])
        self.assertTrue(row["check1"]["passed"])
        self.assertEqual(len(calls), 2)  # turn 1 + one judge call
        self.store = Store(tempfile.mkdtemp())
        calls.clear()
        unit(self.store, scripted(lambda n, m: ("scored", GOOD) if n != "judge" else ("scored", "NOT_SUPPORTED"), calls), ["judge"], citations="enum")
        row = Store(self.store.dir).latest["m/x", "full-enum-judge", CASE["episode"]]
        self.assertTrue(row["forced_abstain"])
        self.assertEqual(row["final"], FORCED)
        self.assertEqual(calls[2][2], verifiers.JUDGE_FAIL + " Answer again in the same JSON format.")  # generic feedback to turn 2
        self.assertEqual(len(calls), 4)  # turn 1, judge, turn 2, judge
        self.assertAlmostEqual(row_cost(row), 0.01 + 0.5 + 0.01 + 0.5)

    def test_judge_prompt_shows_policy_index_cited_records_and_no_gold(self):
        text = judge_prompt(FULL, GOOD)
        self.assertIn(FULL["documents"][0]["text"], text)
        self.assertIn(f"[{CURRENT}]", text)
        self.assertNotIn(f"[{by_role(ACTIVE, 'stale')}]", text)  # only cited records
        self.assertIn("Decision: " + GOOD["decision"], text)

    def test_transient_judge_failure_leaves_the_slot_incomplete(self):
        chat_fn = lambda model, messages, enum, **kw: ({"model": model, "status": "ValueError", "cost": 0} if kw.get("judge")
                                                       else {"model": model, "status": "scored", "cost": 0, "prediction": GOOD, "raw": "{}"})
        unit(self.store, chat_fn, ["judge"])
        self.assertEqual(self.rows()["full-free-judge"]["status"], "ValueError")

    def test_opts_reach_chat_fn_and_are_recorded(self):
        seen = []

        def chat_fn(model, messages, enum, **kw):
            seen.append(kw)
            return {"model": model, "status": "scored", "cost": 0, "prediction": GOOD, "raw": "{}"}

        run_unit("m/x", CASE, GOLD, "full", "enum", ["none"], self.store, chat_fn, "pilot", opts={"order": True})
        self.assertEqual(seen, [{"order": True}])
        self.assertEqual(self.rows()["full-enum-none"]["opts"], {"order": True})

    def test_value_error_and_malformed_body_are_transient(self):
        route = ("deepinfra/bf16", "DeepInfra")
        attempts = []

        def post(payload, key, timeout):
            attempts.append(1)
            if len(attempts) == 1:
                raise json.JSONDecodeError("bad", "x", 0)
            if len(attempts) == 2:
                return ["not", "a", "dict"]
            return {"model": "m/x", "provider": "DeepInfra", "choices": [{"message": {"content": json.dumps(GOOD)}}], "usage": {}}

        row = openrouter.chat("k", "m/x", route, [], post=post, sleep=lambda s: None)
        self.assertEqual((row["status"], row["attempts"]), ("scored", 3))
        self.assertIn("ValueError", openrouter.TRANSIENT)

    def test_think_and_reasoning_payload(self):
        seen = []
        route = ("deepinfra/bf16", "DeepInfra")
        post = lambda payload, key, timeout: seen.append(payload) or {"model": "m/x", "provider": "DeepInfra", "choices": [
            {"message": {"content": json.dumps(GOOD)}}], "usage": {"completion_tokens_details": {"reasoning_tokens": 7}}}
        row = openrouter.chat("k", "m/x", route, [], reasoning={"enabled": True}, max_tokens=4096, post=post)
        self.assertEqual((seen[0]["reasoning"], seen[0]["max_tokens"], row["reasoning_tokens"]), ({"enabled": True}, 4096, 7))
        self.assertEqual(SPECS["openai/gpt-oss-120b"]["reasoning"], {"effort": "low"})

    def test_conditions_and_dry_runs(self):
        self.assertEqual(set(CONDITIONS), {"stress", "p2p2", "ceiling-stress", "ceiling-p2p2", "ceiling-test", "define", "define-p2p2", "main", "counterfactual", "order", "think", "judge", "scale", "repeat", "competent",
                                           "resolved", "selfcons", "p2p"})
        self.assertEqual(CONDITIONS["think"]["models"], ["qwen/qwen3.5-9b", "deepseek/deepseek-v3.2"])
        self.assertEqual(len(CONDITIONS["order"]["models"]), 5)
        self.assertEqual(len(CONDITIONS["main"]["configs"]), 16)
        for cond in ("order", "judge", "think"):
            run_main(["--condition", cond, "--split", "pilot", "--dry-run", "--limit", "3", "--runs-dir", self.tmp.name, "--retry-sleep", "0"])
        rows = Store(self.tmp.name + "/think-dryrun").latest
        self.assertEqual(len(rows), 2 * 2 * 3)
        self.assertTrue(all(r["opts"] == {"think": True} for r in rows.values()))
        self.assertTrue(all(r["turn1"]["reasoning_tokens"] == 50 for r in rows.values()))
        meta = json.loads((Path(self.tmp.name) / "judge-dryrun" / "meta.json").read_text())
        self.assertEqual(meta["configs"], ["full-enum-judge", "full-enum-none"])

    def test_incomplete_slots_exit_nonzero_after_retry_rounds(self):
        import harness.run as run
        attempts = []
        original = run.mock_chat
        run.mock_chat = lambda model, messages, enum, **kw: attempts.append(1) or {"model": model, "status": "http_503", "cost": 0}
        self.addCleanup(setattr, run, "mock_chat", original)
        with self.assertRaises(SystemExit) as ctx:
            run_main(["--split", "pilot", "--dry-run", "--limit", "1", "--runs-dir", self.tmp.name, "--run-name", "x",
                      "--models", "qwen/qwen3.5-9b", "--configs", "full-enum-none", "--max-rounds", "2", "--retry-sleep", "0"])
        self.assertEqual(ctx.exception.code, 1)
        self.assertEqual(len(attempts), 3)  # main pass + 2 retry rounds


def scrambled(records):
    """Same system-of-record fields; everything the resolver must not read is replaced or shuffled."""
    roles = [r["role"] for r in records.values()][::-1]
    return {i: {**r, "role": role, "disposition": "SCRAMBLED", "decision": "SCRAMBLED", "active_source": 9, "decisive_id": "x",
                "source": 1 - r["source"]} for (i, r), role in zip(records.items(), roles)}


class ResolvedTests(unittest.TestCase):
    INDEX = CASE["start"][1]["text"]

    def test_picks_the_latest_record_filed_by_the_review_date_for_each_entry(self):
        self.assertEqual(resolve(self.INDEX, RECORDS, REVIEW), [by_role(0, "current"), by_role(1, "current")])
        archive = view(CASE, GOLD, "resolved")["documents"][2:]
        self.assertEqual({d["id"] for d in archive}, {by_role(0, "current"), by_role(1, "current")})
        self.assertEqual(view(CASE, GOLD, "resolved")["documents"][:2], CASE["start"])
        # before the current record was filed, the stale one is the latest; before anything was filed, nothing resolves
        stale_day = RECORDS[by_role(0, "stale")]["filed"]
        self.assertEqual(resolve(self.INDEX, RECORDS, stale_day)[0], by_role(0, "stale"))
        self.assertEqual(resolve(self.INDEX, RECORDS, "1999-01-01"), [None, None])

    def test_stream_is_exact_when_listed_and_attributes_are_joint_otherwise(self):
        rec = lambda stream, site, units, filed: {"stream": stream, "site": site, "date": "2026-01-02", "units": units, "filed": filed}
        records = {"a": rec("ST-1", "FC-1", 5, "2026-01-03"), "b": rec("ST-1", "FC-1", 5, "2026-01-05"),
                   "late": rec("ST-1", "FC-1", 5, "2026-02-01"), "other": rec("ST-1-S", "FC-1", 5, "2026-01-09"),
                   "site": rec("ST-1", "FC-2", 5, "2026-01-08"), "qty": rec("ST-9", "FC-1", 6, "2026-01-09")}
        by_stream = "Index.\nx: stream ST-1; site FC-1; service date 2026-01-02; 5 units."
        by_attrs = "Index.\nx: site FC-1; service date 2026-01-02; 5 units."
        self.assertEqual(resolve(by_stream, records, "2026-01-10"), ["site"])  # the stream decides, attributes are ignored
        self.assertEqual(resolve(by_attrs, records, "2026-01-10"), ["other"])  # site + date + units jointly, any stream
        self.assertEqual(resolve(by_attrs, records, "2026-01-06"), ["b"])

    def test_resolver_is_blind_to_role_disposition_and_decision(self):
        from harness.run import load_split
        for case, gold in [(CASE, GOLD), *load_split("test"), *load_split("counterfactual")]:
            index = case["start"][1]["text"]
            self.assertEqual(resolve(index, scrambled(gold["records"]), gold["review_date"]),
                             resolve(index, gold["records"], gold["review_date"]))
        bare = {i: {k: r[k] for k in ("stream", "site", "date", "units", "filed")} for i, r in RECORDS.items()}
        self.assertEqual(resolve(self.INDEX, bare, REVIEW), resolve(self.INDEX, RECORDS, REVIEW))  # needs nothing else

    def test_resolved_view_has_the_decisive_record_and_one_record_per_source_in_every_episode(self):
        from harness.run import load_split
        for split, expected in (("test", 288), ("counterfactual", 192)):
            pairs = load_split(split)
            decisive = 0
            for case, gold in pairs:
                records, review = gold["records"], gold["review_date"]
                picked = resolve(case["start"][1]["text"], records, review)
                archive = [d["id"] for d in view(case, gold, "resolved")["documents"][2:]]
                self.assertEqual(sorted(archive), sorted(picked))
                self.assertEqual(sorted(records[i]["source"] for i in archive), [0, 1])  # exactly one per source
                decisive += gold["decisive_id"] in archive
                for i in picked:  # unambiguous: no other eligible record of that stream shares the latest filing date
                    self.assertEqual([j for j, r in records.items() if j != i and r["stream"] == records[i]["stream"]
                                      and r["filed"] == records[i]["filed"]], [])
            self.assertEqual((len(pairs), decisive), (expected, expected))

    def test_resolved_condition_dry_run_and_other_conditions_cannot_select_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_main(["--condition", "resolved", "--split", "pilot", "--dry-run", "--limit", "3", "--runs-dir", tmp, "--retry-sleep", "0"])
            rows = Store(tmp + "/resolved-dryrun").latest
            self.assertEqual(len(rows), 6 * 2 * 3)
            self.assertEqual({r["R"] for r in rows.values()}, {"resolved"})
            self.assertEqual({c for _, c, _ in rows}, {"resolved-enum-none", "resolved-enum-consistency"})
            run_main(["--split", "pilot", "--dry-run", "--limit", "1", "--runs-dir", tmp, "--run-name", "m", "--models", "qwen/qwen3.5-9b",
                      "--configs", "*-enum-none"])
            self.assertEqual(json.loads((Path(tmp) / "m" / "meta.json").read_text())["configs"], ["filtered-enum-none", "full-enum-none"])
        calls = []
        store = Store(tempfile.mkdtemp())
        run_unit("m/x", CASE, GOLD, "resolved", "enum", ["none"], store, scripted(lambda n, m: ("scored", GOOD), calls), "pilot")
        self.assertEqual(len(calls[0][1]), 4)  # enum = policy, cross-reference and the two resolved records
        self.assertNotIn(by_role(ACTIVE, "stale"), calls[0][2])


class SelfConsistencyTests(unittest.TestCase):
    OPTS = {"samples": 3, "temperature": 0.7}

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def run_once(self, chat_fn):
        run_unit("m/x", CASE, GOLD, "full", "enum", ["none"], Store(self.dir), chat_fn, "pilot", opts=self.OPTS)
        return Store(self.dir)

    def test_k_samples_in_one_row_and_sample_zero_is_not_paid_twice(self):
        seen = []

        def chat_fn(model, messages, enum, **kw):
            seen.append(kw)
            return {"model": model, "status": "scored", "cost": 1.0, "prediction": [GOOD, BAD, GOOD][kw["sample"]]}
        store = self.run_once(chat_fn)
        row = store.latest["m/x", "full-enum-none", CASE["episode"]]
        self.assertEqual([k["sample"] for k in seen], [0, 1, 2])
        self.assertTrue(all(k["temperature"] == 0.7 for k in seen))
        self.assertEqual((row["status"], row["V"], row["opts"]), ("complete", "none", self.OPTS))
        self.assertEqual([s["prediction"] for s in row["samples"]], [GOOD, BAD, GOOD])
        self.assertEqual((row["final"], row["turn1"]["reused"]), (GOOD, True))
        self.assertEqual((row_cost(row, counted_only=True), store.spent), (3.0, 3.0))
        self.run_once(chat_fn)  # done: no further calls
        self.assertEqual(len(seen), 3)

    def test_resume_keeps_completed_samples_and_calls_only_the_rest(self):
        calls = []

        def flaky(model, messages, enum, **kw):
            calls.append(kw["sample"])
            fail = kw["sample"] == 1 and calls.count(1) == 1
            return {"model": model, "status": "http_503" if fail else "scored", "cost": 0.0 if fail else 1.0, "prediction": GOOD}
        store = self.run_once(flaky)
        row = store.latest["m/x", "full-enum-none", CASE["episode"]]
        self.assertEqual((row["status"], len(row["samples"]), calls), ("http_503", 2, [0, 1]))
        self.assertFalse(store.done("m/x", "full-enum-none", CASE["episode"]))
        store = self.run_once(flaky)
        row = store.latest["m/x", "full-enum-none", CASE["episode"]]
        self.assertEqual(calls, [0, 1, 1, 2])  # sample 0 was kept
        self.assertEqual((row["status"], len(row["samples"]), row["samples"][0]["reused"]), ("complete", 3, True))
        self.assertEqual(store.spent, 3.0)  # every sample paid once across both rows

    def test_fatal_sample_stops_the_model(self):
        dead = set()
        run_unit("m/x", CASE, GOLD, "full", "enum", ["none"], Store(self.dir), lambda *a, **k: {"model": "m/x", "status": "http_401"},
                 "pilot", dead=dead, opts=self.OPTS)
        self.assertEqual(dead, {"m/x"})

    def test_temperature_reaches_the_payload_and_defaults_to_zero(self):
        import harness.run as run
        seen = []
        post = lambda payload, key, timeout: seen.append(payload) or {"model": "m/x", "provider": "P", "choices": [
            {"message": {"content": json.dumps(GOOD)}}]}
        openrouter.chat("k", "m/x", ("p/bf16", "P"), [], post=post)
        openrouter.chat("k", "m/x", ("p/bf16", "P"), [], temperature=0.7, post=post)
        self.assertEqual([p["temperature"] for p in seen], [0, 0.7])
        kwargs = []
        original = run.chat
        run.chat = lambda *a, **kw: kwargs.append(kw) or {"status": "scored", "cost": 0}
        self.addCleanup(setattr, run, "chat", original)
        model = "qwen/qwen3.5-9b"
        call = run.live_chat("k", Budget(1.0), {SPECS[model]["route"][1]: __import__("threading").BoundedSemaphore(1)})
        call(model, [], None)
        call(model, [], None, samples=5, temperature=0.7, sample=2)
        self.assertEqual([k["temperature"] for k in kwargs], [0, 0.7])
        self.assertNotIn("sample", kwargs[1])

    def test_dry_run_samples_differ_and_estimate_scales_with_k(self):
        import harness.run as run
        with tempfile.TemporaryDirectory() as tmp:
            run_main(["--condition", "selfcons", "--split", "pilot", "--dry-run", "--limit", "4", "--runs-dir", tmp, "--retry-sleep", "0"])
            rows = Store(tmp + "/selfcons-dryrun").latest
            self.assertEqual(len(rows), 6 * 4)
            self.assertTrue(all(len(r["samples"]) == 5 and r["status"] == "complete" for r in rows.values()))
            self.assertTrue(any(len({s["raw"] for s in r["samples"]}) > 1 for r in rows.values()))  # the mock varies by sample
            self.assertEqual(json.loads((Path(tmp) / "selfcons-dryrun" / "meta.json").read_text())["opts"], {"samples": 5, "temperature": 0.7})
            with self.assertRaises(SystemExit):  # a sampled condition has no check arms
                run_main(["--condition", "selfcons", "--split", "pilot", "--dry-run", "--configs", "full-enum-*", "--runs-dir", tmp])
        original = run.live_price
        run.live_price = lambda model, tag: (*SPECS[model]["price"], "embedded")  # no network in tests
        self.addCleanup(setattr, run, "live_price", original)
        cases = list(episodes())[:3]
        totals = []
        for k in (1, 5):
            out = io.StringIO()
            run.estimate(cases, ["qwen/qwen3.5-9b"], ["full-enum-none"], out=out, samples=k)
            totals.append([float(x) for x in out.getvalue().splitlines()[-1].split()[2:]])
        self.assertEqual(totals[0][0], 3)
        self.assertEqual(totals[1][:2], [15, 15])
        self.assertAlmostEqual(totals[1][2], 5 * totals[0][2], places=3)


if __name__ == "__main__":
    unittest.main()
