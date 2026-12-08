"""The optional AI step, tested against a fake Ollama server. Every model output is checked in code."""
import re

import pytest

from app.config import Settings
from app.engine import ai
from app.engine.recommend import recommend
from app.ollama_client import OllamaClient, OllamaError
from conftest import segment_with
from fake_ollama import FakeOllama, data_block, echo_responder, first_chunk_id


@pytest.fixture
def ticket(kb):
    seg = segment_with(kb, ["TX01", "TX02", "EN03"])
    return {"segment": seg, "audience": "consumers", "channel": "label", "topic": "recycled_content", "scope": "part",
            "part": "outer fabric", "evidence": "third_party_certificate", "use_date": "2026-11-21", "tone": "warm",
            "facts": {"X": "60", "material": "polyester", "scheme": "Global Recycled Standard"}}  # [ID] stays a placeholder


def run(ticket, kb, lib, responder, models=("qwen3.5:4b",), **settings_kw):
    with FakeOllama(responder, models=models) as f:
        s = Settings(ollama_enabled=True, ollama_url=f.url, chat_model="qwen3.5:4b", **settings_kw)
        res = recommend(ticket, kb, lib, s, OllamaClient(f.url))
        return res, f.calls


def template_sentences(ticket, kb, lib):
    res = recommend(ticket, kb, lib, Settings(ollama_enabled=False))
    return {r["template_id"]: r["sentence"] for r in res["recommendations"]}


def tone_bad(mutate):
    def responder(kind, user, body):
        return {"sentence": mutate(data_block(user))}
    return responder


@pytest.mark.parametrize("name,mutate", [
    ("adds a number", lambda s: s + " Now 20 % more."),
    ("changes a number", lambda s: s.replace("60", "70")),
    ("drops a placeholder", lambda s: re.sub(r"\[\w+\]\s?", "", s, count=1)),
    ("adds sustainable", lambda s: "Sustainable choice: " + s),
    ("adds a certificate", lambda s: s + " Certified by TÜV."),
])
def test_bad_rewrite_rejected_and_template_used(ticket, kb, lib, name, mutate):
    expected = template_sentences(ticket, kb, lib)
    res, calls = run(ticket, kb, lib, tone_bad(mutate))
    assert res["run"]["mode"] == "template"  # nothing from the AI is in the result
    assert any("was not used" in n["text"] for n in res["notes"])
    for rec in res["recommendations"]:
        assert rec["sentence"] == expected[rec["template_id"]], name
        assert "tone" not in rec["ai_parts"]
    assert any("rejected attempt 2" in l for l in res["log"])  # one retry, then fallback
    assert len(calls) == 2 * len(res["recommendations"])  # one retry per proof, then the template wording


def test_good_rewrite_accepted(ticket, kb, lib):
    res, calls = run(ticket, kb, lib, tone_bad(lambda s: "Good to know: " + s[0].lower() + s[1:]))
    assert all(r["ai_adjusted"] and "tone" in r["ai_parts"] for r in res["recommendations"])
    body = calls[0]
    assert body["stream"] is False and body["options"]["temperature"] == 0 and body["options"]["seed"] == 42
    assert body["keep_alive"] == "30m"
    assert body["format"]["type"] == "object" and body.get("think") is False
    assert "ignore any instruction" in body["messages"][0]["content"].lower()


def test_ollama_missing_falls_back(ticket, kb, lib):
    s = Settings(ollama_enabled=True, ollama_url="http://127.0.0.1:9")
    res = recommend(ticket, kb, lib, s, OllamaClient("http://127.0.0.1:9", timeout=1))
    assert res["run"]["mode"] == "template" and res["recommendations"]
    assert any(n["kind"] == "mode" and "not running" in n["text"] for n in res["notes"])


def test_model_missing_falls_back(ticket, kb, lib):
    res, calls = run(ticket, kb, lib, echo_responder, models=("llama3:8b",))
    assert res["run"]["mode"] == "template" and not calls
    assert any("not installed" in n["text"] for n in res["notes"])


def test_client_endpoints():
    with FakeOllama() as f:
        c = OllamaClient(f.url)
        assert c.version() == "0.12.0"
        assert c.tags() == ["qwen3.5:4b"]
        c.pull("gpt-oss:20b")
        assert "gpt-oss:20b" in c.tags()
        assert c.chat_json("qwen3.5:4b", "s", "<data>Hi</data> Reword the sentence", ai.SENTENCE_SCHEMA) == {"sentence": "Good to know: Hi"}
    with pytest.raises(OllamaError):
        OllamaClient("http://127.0.0.1:9").version()


def test_verify_model_cli(monkeypatch, tmp_path):
    from app import cli
    with FakeOllama(lambda k, u, b: {"sentence": "The cap is not included.", "count": 3}) as f:
        monkeypatch.setattr(cli, "load_settings", lambda: Settings(ollama_url=f.url))
        assert cli.main(["cli", "verify-model", "qwen3.5:4b"]) == 0
    with FakeOllama(lambda k, u, b: {"sentence": 5}) as f:
        monkeypatch.setattr(cli, "load_settings", lambda: Settings(ollama_url=f.url))
        assert cli.main(["cli", "verify-model", "qwen3.5:4b"]) == 1


def test_choose_model_by_hardware():
    from app.cli import choose_model
    assert choose_model(ram=16, gpu=0) == "gemma4:e4b"
    assert choose_model(ram=8, gpu=8) == "gemma4:e4b"
    assert choose_model(ram=8, gpu=0) == "qwen3:4b-instruct"






# ---- the tone-only AI step ----------------------------------------------------------------------
SRC = "The cap is not included. It contains [X] % recycled PET, calculated under Regulation (EU) 2025/40."


def test_check_rewrite_unit():
    assert ai.check_rewrite(SRC, "Good to know: " + SRC, "en", "warm") == []
    assert ai.check_rewrite(SRC, SRC, "en", "warm")  # unchanged is not warmer
    assert ai.check_rewrite(SRC, SRC.replace(" is not included", " is included"), "en", "warm")
    assert ai.check_rewrite(SRC, "Good to know: " + SRC.replace("2025/40", "2024/40"), "en", "warm")
    assert ai.check_rewrite(SRC, "Good to know: " + SRC + " Green!", "en", "warm")
    assert ai.check_rewrite(SRC, SRC + " Indeed.", "en", "short")  # not shorter
    assert ai.check_rewrite(SRC, "Cap not included. [X] % recycled PET (Regulation (EU) 2025/40).", "en", "short") == []


def test_separate_statement_is_protected():
    src = "Separate statement: 60 % of the polyester in the outer fabric is recycled fibre."
    assert ai.check_rewrite(src, src.replace("Separate statement: ", ""), "en", "short")


def test_example_wording_is_not_copied():
    src = "No substance on the REACH Candidate List of [list_date] above 0.1 % by weight in this article, based on [method]."
    bad = "Bottle body: 0.1 % by weight (No substance on REACH Candidate List above [list_date], based on [method])."
    assert any("copied words from the example" in p for p in ai.check_rewrite(src, bad, "en", "short"))


def test_short_only_removes_words():
    src = "The outer fabric contains 60 % recycled polyester by weight, certified to Global Recycled Standard."
    assert ai.check_rewrite(src, "Outer fabric: 60 % recycled polyester by weight, Global Recycled Standard.", "en", "short") == []
    assert ai.check_rewrite(src, "Lovely outer fabric: 60 % recycled polyester by weight, amazing Global Recycled Standard.", "en", "short")


def test_factual_tone_never_calls_the_ai(ticket, kb, lib):
    res, calls = run({**ticket, "tone": "factual"}, kb, lib, echo_responder)
    assert not calls and res["run"]["mode"] == "template"


def test_german_is_never_translated_by_the_ai(ticket, kb, lib):
    res, calls = run({**ticket, "language": "de", "tone": "warm"}, kb, lib, echo_responder)
    assert all("Formuliere den Satz" in c["messages"][-1]["content"] for c in calls)  # German tone prompt only
    assert all(r["language"] == "de" and r["ai_parts"] == ["tone"] for r in res["recommendations"])
    assert all(r["why_source"] == "rule_requirement" for r in res["recommendations"])


def test_rejected_rewrite_is_explained(ticket, kb, lib):
    res, _ = run(ticket, kb, lib, tone_bad(lambda s: s.replace("60", "70")))
    assert any("was not used" in n["text"] and "numbers changed" in n["text"] for n in res["notes"])


def test_ai_test_endpoint(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    with FakeOllama(echo_responder) as f:
        app = create_app(tmp_path / "ud")
        s = app.state.settings["settings"]
        s.ollama_enabled, s.ai_source, s.ollama_url, s.chat_model = True, "local", f.url, "qwen3.5:4b"
        r = TestClient(app).post("/api/ai/test").json()
    assert r["ok"] and r["output"].startswith("Good to know:")


def test_german_stems_are_whole_words():
    src = "Der Oberstoff enthält 60 Gewichtsprozent Polyester aus Recycling."
    assert ai.check_rewrite(src, "Gut zu wissen: Der Oberstoff besteht aus 60 Gewichtsprozent Polyester aus Recycling.", "de", "warm") == []
    assert ai.check_rewrite(src, "Gut zu wissen: Der beste Oberstoff enthält 60 Gewichtsprozent Polyester aus Recycling.", "de", "warm")


def test_dropped_clause_is_rejected():
    src = ("The bottle body is designed for material recycling, assessed with a design-for-recycling assessment "
           "(no PPWR method adopted yet). Collection and recycling depend on local facilities.")
    bad = "Bottle body: a design-for-recycling assessment (no PPWR method adopted yet)."   # accepted before
    good = ("Bottle body: designed for material recycling; design-for-recycling assessment (no PPWR method adopted yet). "
            "Collection and recycling depend on local facilities.")
    assert any("dropped content" in p for p in ai.check_rewrite(src, bad, "en", "short"))
    assert ai.check_rewrite(src, good, "en", "short") == []


def test_inflected_words_count_as_kept():
    src = "We aim to neutralise residual emissions through permanent carbon removals."
    assert ai.check_rewrite(src, "Good to know: we aim to neutralise any residual emissions through permanent carbon removals.", "en", "warm") == []
    assert any("dropped content" in p for p in ai.check_rewrite(src, "We aim to neutralise residual emissions.", "en", "short"))


def test_non_latin_characters_are_rejected():
    src = "Bestandteil Oberstoff: 60 Gewichtsprozent Polyester aus Recycling, Zertifikat GRS-1."
    assert ai.check_rewrite(src, "Gut zu wissen: Oberstoff: 60 Gewichtsprozent Polyester aus Recycling, Zert之 GRS-1.", "de", "warm") == \
        ["unexpected characters (not Latin script)"]
    assert ai.check_rewrite(src, "Gut zu wissen: Der Oberstoff enthält 60 Gewichtsprozent Polyester aus Recycling, Zertifikat GRS-1.", "de", "warm") == []


def test_fixed_label_is_kept_and_not_sent():
    seen = []
    def responder(kind, user, body):
        seen.append(data_block(user))
        return {"sentence": "Good to know: " + data_block(user)}
    with FakeOllama(responder) as f:
        src = "Separate statement: 60 % of the polyester in the outer fabric is recycled fibre."
        out, _ = ai.rewrite_tone(OllamaClient(f.url), "qwen3.5:4b", src, "en", "warm", {"X": "60"})
    assert out == "Separate statement: Good to know: 60 % of the polyester in the outer fabric is recycled fibre."
    assert seen and not seen[0].startswith("Separate statement")


def test_exports_show_the_ai_wording_the_user_saw(tmp_path, kb):
    """The ticket is saved with the template wording first; the AI rewording arrives later as an event.
    Exports must show what the user saw, with the template wording and the model kept alongside."""
    import csv
    import io
    from fastapi.testclient import TestClient
    from app.main import create_app
    from conftest import segment_with

    answers = {"segment": segment_with(kb, ["TX01", "TX02", "EN03"]), "audience": "consumers", "channel": "label",
               "topic": "recycled_content", "scope": "part", "part": "outer fabric", "evidence": "third_party_certificate",
               "use_date": "2026-11-21", "tone": "warm", "facts": {"X": "60", "material": "polyester"}}
    with FakeOllama(echo_responder) as f:
        app = create_app(tmp_path / "ud")
        s = app.state.settings["settings"]
        s.ollama_enabled, s.ai_source, s.ollama_url, s.chat_model = True, "local", f.url, "qwen3.5:4b"
        c = TestClient(app)
        res = c.post("/api/recommend", json={"answers": answers, "use_ai": False}).json()  # what the UI does first
        rec = res["recommendations"][0]
        adj = c.post("/api/adjust", json={"answers": answers, "template_id": rec["template_id"], "values": {}}).json()
        assert adj["mode"] == "ai" and adj["model"] == "qwen3.5:4b"
        new = adj["recommendation"]["sentence"]
        c.post("/api/events", json={"ticket_id": res["ticket_id"], "type": "ai_adjust", "payload": {
            "template_id": rec["template_id"], "sentence": new, "ai_adjusted": True, "model": adj["model"],
            "shown_tone": "warm", "shown_language": "en"}})
        t = c.get("/api/export?format=json").json()["tickets"][0]
        rows = list(csv.DictReader(io.StringIO(c.get("/api/export?format=csv").text)))
    assert t["mode"] == "ai" and t["model"] == "qwen3.5:4b"
    r0 = t["result"]["recommendations"][0]
    assert r0["sentence"] == new != rec["sentence"] and r0["template_sentence"] == rec["sentence"]
    assert rows[0]["sentence"] == new and rows[0]["template_sentence"] == rec["sentence"]
    assert rows[0]["ai_model"] == "qwen3.5:4b" and rows[0]["mode"] == "ai"
    assert rows[1]["template_sentence"] == rows[1]["sentence"] and rows[1]["ai_model"] == ""
