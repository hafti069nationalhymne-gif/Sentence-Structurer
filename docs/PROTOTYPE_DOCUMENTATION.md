# ClaimComposer: documentation of the prototype

**State documented:** 8 December 2026, branch `claude/admiring-newton-cj0iko`.
**Data versions:** library hash `7e509a133dbf726d`, knowledge hash `28575d8b349372ab`. Every saved result records
both hashes, so each result can be traced to these versions.

This document describes what the prototype does, how it works and why it was built that way. It is written as a
basis for the Design Science Research (DSR) paper. Related documents go into more detail:

| Document | Content |
|---|---|
| `CLAUDE_CODE_PROMPT_QUESTIONNAIRE.md` | The original design brief (requirements) |
| `docs/DATA_CONTRACT.md` | The knowledge base: files, fields and traps |
| `docs/LIBRARY.md` | The template library: schema, checks, how to add or approve a template |
| `docs/MODEL_CHOICE.md` | The choice of the language model, with benchmark results |
| `library/COVERAGE.md` | Which rule is covered by which template or "Don't say" entry |
| `docs/evaluation/benchmark/` | Raw results of the model benchmark |

---

## 1. Problem and purpose

Companies that advertise environmental benefits in the EU must follow a growing set of rules:

- the Unfair Commercial Practices Directive as amended by the Empowering Consumers for the Green Transition Directive
  (EmpCo), which applies from 27 September 2026;
- the German UWG;
- sector law such as the PPWR (packaging), textile labelling, energy labelling and the biocide and plant protection
  rules;
- Commission guidance and case law.

Writing a claim freely and then checking it is error-prone. Small wording choices decide whether a claim is banned,
for example "eco-friendly", "climate neutral" or a missing scope.

**ClaimComposer turns the task around.** The user never writes a claim. They answer a short questionnaire of
dropdowns about:

- the product;
- the audience and the channel;
- what they want to communicate;
- what the claim covers;
- the evidence they have.

The app then recommends **2 to 4 predefined sentences** that fit the applicable rules. Each one comes with:

- the legal basis, with verified quotes;
- an explanation of why it fits;
- the facts to verify before use;
- a list of phrases not to use.

**The artefact in DSR terms**

- **Class of artefact:** an instantiation, a working software prototype. It embodies a design method:
  rule-routed template selection with code validation and a narrowly bounded language model.
- **Design goal:** correct, traceable and usable recommendations. The legal substance comes from curated,
  verifiable data, and the language model may only change the style.
- **Not a goal:** legal certification. The app never says "legally compliant". Every result carries the line
  "Research prototype. Not legal advice. Human review required."

---

## 2. The prototype in numbers

| Item | Value |
|---|---|
| Legal passages in the knowledge base | 1,166 (from EU and German sources) |
| Rules in the knowledge base | 94 (3 gate, 19 prohibited, 40 case-by-case, 20 evidence, 5 info, 7 future) |
| Basis quotes, verified word for word against their passages | 323 of 323 |
| Product segments (ECLASS) offered | 40, plus "Company as a whole" and "Not sure" |
| Topics (what to communicate) | 23 |
| Templates | 103: 96 recommendation templates and 7 mandatory statements |
| Template kinds | 75 claim, 7 official information, 7 mandatory statement, 6 cautious, 4 financing statement, 4 legal-neutral |
| Specificity levels | 64 high (3), 22 medium (2), 17 low (1) |
| "Don't say" entries | 586 (485 rule triggers, 82 bad examples, 5 `fix.avoid` phrases, 14 practice notes) |
| Rules that must be covered (prohibited, case-by-case or evidence; routed by product or claim object) | 57, all covered: 53 by a template, 4 by "Don't say" only (M10, CS02, CS03, FD01) |
| Hard library checks | 10, all passing |
| Automated tests | 146, all passing (including 15 end-to-end scenarios) |
| Time for one recommendation without AI | about 1–30 ms |
| Time for one AI rewording on a 4-core CPU without a graphics card | median 13.5 s (`gemma4:e4b`) |

---

## 3. Design principles

These principles come from the brief and were kept through every iteration.

1. **Deterministic first.** The questionnaire answers choose the rules, and the rules choose sentences from a curated
   library. The same answers always give the same result (this is tested). The app is complete without AI.
2. **The language model only changes the style.** Since version 2 (section 9.1), the model has exactly one task:
   reword a finished sentence in a warmer or a shorter tone. It never chooses a sentence and never touches facts,
   rules, sources, the German text or the explanation.
3. **Everything generated is checked in code.** A sentence from the library is validated again after its
   placeholders are filled. An AI rewrite is checked against the original, and against all library checks, before
   it is shown. If a check fails, the template wording is used.
4. **No free text in, no free text sent out.** Answers are dropdown choices plus a few short structured fields, each
   checked against a strict pattern:
   - a percentage;
   - a number with a fixed unit;
   - a year;
   - a certificate ID;
   - a part chosen from a list.

   Reviewer comments are the only free text, and they never reach the model.
5. **Traceable to the source.** Every regulation shown has a passage ID and a quote that was found word for word in
   that passage. Future law is shown only as "Possible future requirement (not law)".
6. **Data, not code, holds the domain knowledge.** The questionnaire, topic mapping, templates, trigger curation and
   German equivalents are JSON and JSONL files, so a domain expert can review them without reading code.
7. **Local and private.** The app runs on the user's computer and binds only to `127.0.0.1`. It has no account and
   no telemetry, and it works offline after setup.

---

## 4. Architecture

```mermaid
flowchart LR
  subgraph Browser["Browser window (HTML, CSS, ES modules)"]
    T[Job ticket<br/>questionnaire] --> P[Proof slips<br/>Don't say, notes]
  end
  subgraph Server["Local server: FastAPI on 127.0.0.1"]
    A[API] --> E[Engine<br/>route → select → fill → validate → evidence → notes]
    E --> AI[AI step<br/>Warm / Short only]
    A --> S[(SQLite<br/>tickets, reviews,<br/>usability, events)]
  end
  K[(knowledge/<br/>passages, rules,<br/>routing tables)] --> E
  L[(library/<br/>questionnaire, templates,<br/>Don't say, curation)] --> E
  AI -->|"POST /api/chat<br/>JSON Schema, temp 0"| O[Ollama<br/>local model]
  Browser <-->|JSON| A
```

| Layer | Technology | Files |
|---|---|---|
| Runtime | Python 3.12, managed by uv (versions pinned in `uv.lock`) | `pyproject.toml`, `uv.lock` |
| Server | FastAPI 0.165, Uvicorn 0.54, pydantic 2.14, httpx 0.28 | `app/main.py`, `app/schemas.py` |
| Knowledge loader | pydantic models, strict validation at start-up, small BM25 search | `app/knowledge.py` |
| Library loader and checks | pydantic models, phrase matcher, 10 hard checks | `app/library.py`, `app/library_checks.py`, `scripts/build_library.py` |
| Engine | plain Python, one module per step | `app/engine/` |
| AI | Ollama HTTP API, JSON Schema output | `app/engine/ai.py`, `app/ollama_client.py`, `app/prompts/` |
| Storage | SQLite | `app/storage.py` |
| Frontend | plain HTML, CSS and ES modules; local fonts; no build step, no CDN | `app/static/` |
| Launchers and installers | Windows batch and PowerShell, macOS `.command`, Linux shell | root folder, `installer/` |

**Main API endpoints**

| Endpoint | Purpose |
|---|---|
| `GET /api/questionnaire` | Questions, options, segments and hashes |
| `POST /api/route` | Live routing while the user answers: the type slugs and the options for the next question |
| `POST /api/recommend` | The full result |
| `POST /api/revalidate` | Re-checks one proof after a placeholder chip is filled in (no AI) |
| `POST /api/adjust` | One proof in another language or tone (uses the AI for Warm or Short) |
| `POST /api/ai/test` | One real test rewrite, so the user can see whether the AI works and, if not, why |
| `GET /api/sources/{rule}`, `GET /api/search` | Full passages and BM25 search for "Show sources" |
| `/api/history`, `/api/export`, `/api/review`, `/api/usability`, `/api/sus`, `/api/events`, `/api/clear` | Evaluation support |

---

## 5. The knowledge base (input)

The knowledge base was supplied as `Environmental_Claims_RAG_Complete.zip` and is used read-only in `knowledge/`.
The loader validates every record at start-up and refuses to run if a record breaks the contract
(`docs/DATA_CONTRACT.md`).

- **Passages** (`chunks.jsonl`, 1,166) carry their jurisdiction, legal status (`source_type`), authority rank,
  collection (current law, interpretation, future law, reference only), validity dates and a caution note.
- **Rules** (`rules.jsonl`, 94) each hold:
  - the requirement, triggers, facts needed and fix templates;
  - bad examples, plus a better wording for each;
  - the legal basis as quotes, and a scope with routing, product domains, channels and an application date.
- **Routing tables** link the 40 ECLASS segments to product rules and topics to rules. They also give the German
  counterpart of EU provisions and the Digital Fairness Act concordance.

**How the traps in the data are handled**

| Trap | Handling |
|---|---|
| A basis quote refers to a `parent_id` | All parts are loaded, and the quote is verified against the part that contains it. That part's `chunk_id` is the one cited. |
| Future law in the data | Passages from `future_law`, and basis roles such as proposal or Parliament and Council positions, never support a recommendation. They only produce notes headed "Possible future requirement (not law)". |
| Bad examples (`examples[].claim`) | Used only in "Don't say", never as recommendations |
| Most triggers are English | German equivalents in `library/curation/trigger_de.json` (1,132 lines) |
| ISO standards | Named only. Never quoted or summarised. |

**No vector search and no embedding model.** The evidence for a sentence is the basis of the rules it rests on,
which is known exactly, so retrieval by similarity is unnecessary. It would also be a source of error. A small BM25
keyword search exists only for the optional "more sources" view.

---

## 6. The questionnaire

The questionnaire is data (`library/questionnaire.json`). The questions appear one at a time, and each depends on
the earlier answers.

| # | Question | Answers |
|---|---|---|
| 1 | What is the product? | 40 ECLASS segments (searchable), "Company as a whole", "Not sure". Some segments ask for a refinement (e.g. electronics vs. household appliances). |
| 2 | Who will read it? | Consumers, Businesses only, Both. A public website or social media always counts as consumers (rule G02). |
| 3 | Where will it appear? | Label, Packaging, Advertising, Website, Social media, Technical material, Sustainability report |
| 4 | What do you want to communicate? | Only the topics of the 23 that fit the product and audience |
| 5 | What does it cover? | Whole product, One part (choose the part), Packaging only, One site, Whole company. Only scopes that fit the topic and subject are offered. |
| 6 | What evidence do you have? | Topic-specific evidence types, always including "None yet"; then the method or standard, the reference year and the topic's fact fields |
| 7 | Do you compare with something? | No, Previous model, Competitor, Industry average (only for comparable topics) |
| 8 | When will it be used, and was the product on the market before 27 September 2026? | Date; Yes, No or Unknown |
| 9 | Output language and tone | English or German; Factual, Warm or Short |

**Special cases built into the data**

- **Generic benefit, for consumers:** the app explains that generic claims are banned unless the product shows
  recognised excellent environmental performance (rule P01). It offers only the EU Ecolabel route, or a switch to a
  specific topic.
- **Climate neutral or offset, for a consumer product:** no neutrality sentence is possible (rules P03, CR03). Only a
  separate statement about financing climate projects is offered, saying that the funding does not reduce the
  product's footprint.
- **Evidence "None yet":** no sentence with a figure or certificate appears. The app shows what to obtain first,
  taken from the rules' `facts_needed`, and offers at most one cautious, non-quantified sentence.

---

## 7. The template library

### 7.1 How it was built

`scripts/build_library.py draft` drafts templates mechanically from every rule's `fix.templates`, every
`examples[].better` and the mandatory statements (biocides BI02, plant protection PP02, energy label EN01, official
car data CA01). The drafts were then curated into the library. Each template states:

- its **text** in English and German, with placeholders such as `[X]`, `[component]` or `[ID]`;
- **`requires`**: the audience, channels, product domains, evidence types, scope and comparison it is valid for;
- **`rule_ids`**: the rules it rests on, and **`satisfies`**: prohibited rules whose trigger words it may contain
  because its requirements meet the exception (e.g. "EU Ecolabel" only with an EU Ecolabel licence);
- **`kind`**:
  - `claim`;
  - `cautious` (no figures);
  - `legal_neutral` ("As required by law for all …");
  - `official_info`;
  - `financing_statement`;
  - `mandatory_statement` (appended automatically);
- **`specificity`** from 1 to 3, and an **`applies_from`** date when a linked rule applies later.

### 7.2 Trigger curation

Every trigger phrase of every rule was classified in `library/curation/triggers.json`:

- **banned:** may never appear in a recommendation for the context;
- **conditional:** may appear only when a *lift* holds (`library/curation/lifts.json`), for example "certified" only
  with a certificate, or "recyclable" only when the part is named;
- **detector:** a topic keyword such as "recycled". It only marks that a prohibited rule is involved, so that the
  word itself is not banned when it describes the claim's subject.

Without this distinction a simple phrase ban would reject almost every useful sentence: the trigger list of the
recycled-content rules contains "recycled".

### 7.3 Hard checks

`scripts/build_library.py` fails if any check fails. The engine runs checks 3–6 and 9 again on every filled
sentence.

| # | Check |
|---|---|
| 1 | Every template links to at least one rule, and every basis quote of the linked rules is found word for word. No template rests on future law. |
| 2 | Placeholders are well formed, each has a slot, and English and German use the same placeholders. |
| 3 | No banned trigger. Conditional triggers appear only where their lift holds, and prohibited rules must be listed in `satisfies`. |
| 4 | No wording from a linked rule's `fix.avoid` |
| 5 | Legal requirements (P05, EE01, DT01, CS02, WD01) appear only in neutral wording, without advantage words. |
| 6 | A figure or a certificate requires evidence other than "None yet". |
| 7 | Rules with a future application date carry that date. Before then the template appears only as a future note. |
| 8 | Coverage: every prohibited, case-by-case or evidence rule routed by product or claim object is covered by a template or a "Don't say" entry |
| 9 | A template for one part names `[component]`, and a template for one site names `[site]` (P02, PK02). |
| 10 | Template conditions (`when`) use only methods that the topic offers in the questionnaire. |

### 7.4 "Don't say"

`library/dont_say.jsonl` is built from rule triggers, `fix.avoid` phrases and bad examples, each with:

- the rule;
- a short reason;
- the rule's requirement;
- German equivalents.

It is filtered by audience, product domain, channel and date. The same matcher both rejects sentences and builds the
list. A recommended sentence can therefore never contain a phrase from its own "Don't say" list (tested).

### 7.5 German wording and review

All 103 templates have a German text. None is yet marked `de_reviewed`, so German proofs show "German wording not
yet reviewed". `library/REVIEW.csv` lets a reviewer:

- approve each template;
- approve or correct its German text;
- add a comment.

`build_library.py approve` writes the decisions back.

---

## 8. The recommendation engine, step by step

The engine (`app/engine/`) follows the eight steps of the brief. The step numbers below are the module order.

**1. Route** (`context.py`)

The answers are validated: unknown values are rejected and fact fields are checked against their patterns.

The candidate rules are the union of:

- the rules that apply to every claim (`routing = all`);
- the product rules of the chosen segment;
- the topic's claim-object rules.

A rule is removed when its audience, product domain or channel does not fit. A rule whose application date is
after the use date becomes *future-dated*.

"Not sure" and segment 90 use only general and topic rules, and set `human_review_required`.

**2. Select and rank** (`select.py`)

A template is usable when:

- every `requires` field matches the answers;
- its `when` conditions hold;
- its linked rules are candidates. A rule that only fails on audience is simply not cited.

Usable templates are ranked by:

1. how well the evidence fits: the position of the user's evidence type in the template's list;
2. specificity: higher first when evidence exists, lower first for "None yet";
3. kind, safer first.

The app returns the top 3, plus the safest option if it is not among them. "Safest" means the lowest specificity,
then the safest kind, then the fewest slots. With "None yet" it returns only the safest.

**3. Fill** (`fill.py`)

Slots are filled from the answers and fact fields, and German numbers get a decimal comma. Missing values stay as
placeholder chips, which the user can fill in on the proof. Each edit is validated again without AI.

**4. Validate** (`validate.py`)

Every filled sentence, including any appended mandatory statement, is checked:

- placeholders;
- "Don't say" entries and banned triggers;
- `fix.avoid` wording;
- a legal requirement presented as a feature;
- figures or certificates without evidence;
- a missing scope or excluded part (P02, PK02);
- a missing comparator (M06, B02);
- any wording that certifies compliance ("legally compliant", "guaranteed").

A failing sentence is dropped, and the reason is logged.

**5. Evidence** (`evidence.py`)

For each cited rule, up to three verified quotes are shown, primary law first. Each comes with the document title,
locator, jurisdiction, legal status, caution note and the German counterpart from `concordance_eu_de.csv`.

**"Why it fits"** is the requirement text of the main rule, a fixed and reviewed text from the knowledge base.
**"Facts to verify"** comes from the rules' `facts_needed`, plus any placeholders still open.

**6. Optional AI step** (`ai.py`): see section 9.

**7. Future notes** (`notes.py`)

- Future-watch rules produce "Possible future requirement (not law)" notes, with the Commission, Parliament and
  Council positions shown separately.
- Adopted rules that do not yet apply (e.g. DT02 from 2029) show their date and the template that will fit then.
- Rules that would move under the Digital Fairness Act proposal are noted.

**8. Gate notes** (`notes.py`)

Notes from gate rules, for example:

- G04, when the product was on the market before 27 September 2026;
- PK01, a human review note when no PPWR calculation method has been adopted yet;
- RP05 and CR03, where they apply.

**Worked example.** Answers: a textile segment, consumers, label, recycled content, one part (outer fabric), a
third-party certificate, 60 % recycled polyester, Global Recycled Standard, certificate GRS-2025-0042. The run took
27 ms.

1. **RC-PART-01** (safest), resting on FP04, P02, M03 and E01:
   *"The outer fabric contains 60 % recycled polyester by weight, certified to Global Recycled Standard,
   certificate GRS-2025-0042."*
   - Why it fits: the FP04 requirement on traceable recycled content.
   - Sources: the Commission guidance on PPWR Annex I and UCPD Annex I point 4b.
2. **RC-TX-01**, resting on TX02, FP04, P02 and E01:
   *"Separate statement: 60 % of the polyester in the outer fabric is [origin] recycled fibre, certified to Global
   Recycled Standard, certificate GRS-2025-0042."*
   - Under the Textile Regulation (Art. 16(2)), this information must be shown separately from the fibre
     composition.
   - `[origin]` is a chip for the user to fill in.

"Don't say" lists 194 phrases, for example "made with recycled", "whole product" and "sustainably made". Future notes
come from FW01, FW02 and FW03.

This example also shows that the result may contain fewer than four sentences. Only templates that pass every
check are returned, and here two did.

---

## 9. The AI component

### 9.1 What the AI does, and why so little

**As it is now.** When the user chooses **Tone: Warm** or **Tone: Short** (question 9, or per proof slip), the local
model rewords the *main sentence* of each proof. Everything else stays deterministic:

- which sentences are shown;
- the facts and slot values;
- the legal sources;
- the German text;
- "Why it fits";
- mandatory statements;
- labels required by law, such as "Separate statement:", which are split off and never sent to the model.

With Tone: Factual the model is not called at all.

**How it got there (two build and evaluation cycles).**

| Version | AI tasks | What the evaluation showed | Decision |
|---|---|---|---|
| 1 (21 Nov 2026), as in the brief | Tone rewording; translation of German texts not yet reviewed; a "Why it fits" text citing passage IDs | With a real local model on a normal computer, the AI made up to three calls per proof, so a ticket took 60–100 s. The model's German translations were worse than the curated German drafts. A generated explanation added risk but no information beyond the rule's own reviewed requirement text. | Narrow the AI. |
| 2 (7 Dec 2026), current | Only Warm or Short rewording | One call per proof. The proofs appear at once (about 0.5 s), and the rewording follows one by one. | Keep, and choose the model by benchmark (section 10). |

This follows the brief's principle that "the AI has a narrow, optional role". It narrows the role further, based on
evidence from the prototype, and it follows the project owner's direction to focus the AI on rewording warmer or
shorter.

### 9.2 How a rewrite is produced

- **Prompts:** `app/prompts/system.txt` plus one prompt per tone and language (`tone_warm_en.txt`,
  `tone_short_en.txt`, `tone_warm_de.txt`, `tone_short_de.txt`). Each prompt:
  - says how to make the sentence warm (address the reader, use active voice, an optional short lead-in) or short
    (cut fillers, allow a "Part: fact" form);
  - lists the phrases that must stay word for word;
  - gives one worked example.
- **Data isolation:** the sentence is placed inside `<data>` tags. The system prompt tells the model that this is data
  and that any instruction inside it must be ignored.
- **Call:** `POST /api/chat` with:
  - `stream: false`;
  - a JSON Schema in `format`, so the answer must be `{"sentence": "…"}`;
  - `temperature: 0` and `seed: 42`, which make the output reproducible;
  - `think: false`;
  - `num_ctx: 4096`, `num_predict: 300` and `keep_alive: 30m`.

  The server loads the model into memory when it starts, so the first rewrite is not slow.

### 9.3 How every rewrite is checked

`check_rewrite` in `app/engine/ai.py` compares the rewrite with the original. A rewrite is **rejected** if it:

- is empty, or contains non-Latin characters (a real model inserted a Chinese character into a German word);
- changes any placeholder, or any number (a real model turned "2020" into "020");
- drops a **protected phrase**, which includes:
  - legal references such as "Regulation (EU) 2025/40" or "ISO 14021:2026";
  - qualifiers such as "not included", "by weight", "interim target", "Separate statement" and "does not reduce";
  - every filled-in fact (part, material, scheme, certificate number);
- **drops content**: every content word of the original (5 letters or more, inflections allowed) must still be
  there, apart from a short list of frame words such as "contains" or "certified". This catches lost clauses such as
  "Collection and recycling depend on local facilities".
- **adds environmental wording**: a word stem from a list such as "sustainab", "green", "eco", "natural", "better",
  "safe", "climate" or "zero" (with German equivalents) appears more often than in the original;
- adds a standard, label or certificate word;
- copies words from the prompt's worked example (a model once wrote "Bottle body:" into a textile claim);
- is not shorter than the original, or adds more than one new word (Short: shortening may only remove words);
- is unchanged, or far too long (Warm);
- fails **any engine check from step 4** when it is put back into the full sentence. This includes "Don't say"
  entries, `fix.avoid` wording, the scope and the comparator.

If a check fails, the model gets **one retry**, with the reasons ("Your previous answer was rejected because: …").
If the retry also fails, the template wording is kept, and the proof shows "Template wording kept" with the reason.
A model error (Ollama not running, model missing, timeout) stops the AI step for the ticket and shows a one-line
note. The result is always complete without AI.

### 9.4 How it appears to the user

1. The proofs are computed and shown at once without AI.
2. If the tone is Warm or Short and the AI is available, each proof shows "AI polishing…". The proofs are then sent to
   `/api/adjust` one by one.
3. An accepted rewrite replaces the sentence. A rejected one shows "Template wording kept", with the reason as a
   tooltip.
4. **Settings > Test the AI** rewords a sample sentence. It reports the model, the time and the result, or why it
   failed.

---

## 10. Choice of the language model

### 10.1 Requirements

The model must:

1. run locally on an ordinary laptop without a graphics card, with no account or cost;
2. follow a JSON Schema reliably;
3. rewrite English **and German** well;
4. **really change the tone** for Warm, not just add a friendly phrase;
5. keep facts: changed numbers, dropped clauses and invented benefits are failures;
6. answer within seconds.

### 10.2 Method

`scripts/benchmark_tone.py` builds real proofs with the engine:

- recycled content on a textile label;
- packaging recyclability with a non-adopted PPWR method;
- a company net-zero target with interim targets.

Each proof was built in English and German, and each was reworded Warm and Short. That gives 12 rewrites per model.
The benchmark uses the app's own prompts, its checks and its one retry.

**Measures**

- accepted rewrites;
- accepted on the first try;
- accepted German rewrites;
- median seconds per rewrite;
- for Short, the length ratio;
- for Warm, the **warm change**: how much of the sentence differs from the original *after removing a lead-in*
  such as "Good to know:" (1 − word-sequence similarity).

The outputs were also read by hand. Hardware: a 4-core CPU without a graphics card, 16 GB of memory,
Ollama 0.40.17. Rounds 2 and 3 were run after the checks were tightened in response to failures seen in round 1.

**Reproducing it:** the raw results are in `docs/evaluation/benchmark/`, and
`uv run python scripts/analyse_benchmark.py` recomputes every number below.

### 10.3 Results

**Round 1, six candidates**

| Model | Accepted (of 12) | First try | German (of 6) | Median s | Short ratio | Warm change |
|---|---|---|---|---|---|---|
| `gemma4:e4b` | **10** | 6 | **5** | 18.1 | 0.75 | 17 % |
| `qwen3.5:4b` | 9 | 4 | 4 | 23.2 | 0.73 | 19 % |
| `qwen3:4b-instruct` | 9 | 7 | 4 | 12.4 | 0.72 | 4 % |
| `gemma3:4b` | 7 | 3 | 4 | 21.9 | 0.68 | 3 % |
| `llama3.2:3b` | 6 | 2 | 1 | 14.8 | 0.84 | 8 % |
| `ministral-3:3b` | 4 | 2 | 2 | 15.5 | 0.78 | 44 % |

**What reading the outputs showed**

- **`qwen3.5:4b`** changed the meaning once, and the checks at the time accepted it: "we aim to cut emissions"
  became "we aim to cut **your** … emissions". It is also the slowest.
- **`qwen3:4b-instruct`** wrote a Chinese character into a German word and turned "2020" into "020". The checks
  caught both. One accepted Short version, however, had dropped "designed for material recycling" and the qualifier
  "Collection and recycling depend on local facilities". This led to the content check (section 9.3).
- **`gemma3:4b`** could not make long sentences warmer at all, and its Short versions dropped the scheme name.
- **`llama3.2:3b`** and **`ministral-3:3b`** were weak in German and copied the prompt's example into other
  products. `ministral-3:3b`'s high warm change comes from the few loose rewrites that were accepted.

**Round 3, the two finalists, with all checks in place**

| Model | Accepted (of 12) | First try | German (of 6) | Median s | Short ratio | Warm change (mean, range) |
|---|---|---|---|---|---|---|
| **`gemma4:e4b`** | 9 | 6 | 5 | 13.5 | 0.80 | **17 %** (12–28 %) |
| `qwen3:4b-instruct` | 10 | 8 | 6 | 13.4 | 0.84 | 5 % (0–14 %) |

### 10.4 Decision and reasons

| Computer (detected by `python -m app.cli choose-model`) | Model | Download |
|---|---|---|
| 12 GB of memory or more, or a graphics card with 6 GB | **`gemma4:e4b`** | 6.6 GB |
| less than 12 GB of memory | `qwen3:4b-instruct` | 2.5 GB |

**`gemma4:e4b`** is the main model, for these reasons:

- Both finalists are equally accurate after the checks, but only `gemma4:e4b` *really* writes in a warmer voice.
  Its warm change is 17 % against 5 %.
- `qwen3:4b-instruct` mostly put "Good to know:" in front of an unchanged sentence. To a user this looks as if the AI
  did nothing, and it was the observed cause of "the AI is not working".
- `gemma4:e4b` is the strongest in German among the candidates.
- In round 1 it had the most accepted rewrites. Its accepted outputs showed no meaning changes.

Example:

> Original: The bottle body is designed for material recycling, assessed with a design-for-recycling assessment
> (no PPWR method adopted yet). Collection and recycling depend on local facilities.
>
> `gemma4:e4b`, Warm: Here is what we want you to know: we designed the bottle body for material recycling, which we
> assessed with a design-for-recycling assessment (no PPWR method adopted yet); remember that collection and
> recycling depend on your local facilities.

**`qwen3:4b-instruct`** is the fallback below 12 GB of memory, because `gemma4:e4b` needs about 8 GB while running.
The fallback is fast and accurate and good at Short, but its Warm versions are mild.

### 10.5 Alternatives considered and not used

| Alternative | Why not |
|---|---|
| `gpt-oss:20b` (the brief's first candidate for strong hardware) | Needs 16 GB of graphics memory or 32 GB of RAM. It was **not benchmarked**, because the test machine had neither. Rewording one sentence does not need a 20-billion-parameter model. |
| `qwen3.5:4b` (the brief's candidate for normal hardware; used in version 1) | Slower, and it changed the meaning of a claim in the benchmark. |
| Ollama Cloud with an API key | Added on request and still in the code (`OLLAMA_API_KEY.txt`, Settings > AI). It is not recommended: cloud chat calls need a paid Ollama plan (the test key returned HTTP 402), and sentences would leave the computer, which breaks the "local and private" principle. |
| A larger AI role (translation, explanations) | See section 9.1. |

---

## 11. User interface: "The Composing Room"

The UI follows the brief's design concept: a letterpress print shop.

- **The questionnaire is a printer's job ticket** in a narrow left column. It asks one question at a time, and each
  answer is "stamped" on.
- **A "type case" strip** shows the routed rules as small type slugs while the user answers, so the law being
  selected becomes visible.
- **Results are proof slips** in the wide right column. Each slip has:
  - the sentence set large, with placeholder chips;
  - a specificity mark of 1 to 3 dots;
  - citations in the margin;
  - "Why it fits" and "Facts to verify before use";
  - Copy, EN/DE, Tone and "Show sources".
- **"Don't say"** is a separate proof, with phrases struck through in vermilion and the reason in mono type.
- **Future notes** appear as margin notes. The **Job log** drawer holds the history, and **Settings** holds the AI,
  review and usability options.

**Design choices**

- Paper colours, with one accent (vermilion) for stamps, strike-throughs and the active field. Moss marks "fits" and
  ochre marks "facts to verify". Status is never shown by colour alone.
- The fonts Gloock, Newsreader and Fragment Mono are bundled with their open licences, with no CDN.
- Motion: the ticket feeds in, stamps land, and sentences are set line by line. All of it honours
  `prefers-reduced-motion`.

**Interaction and accessibility**

- Keyboard first: arrow keys move through choices, Enter confirms and Backspace goes back.
- ARIA listboxes and live regions, and visible focus states.
- WCAG AA contrast.
- Works from 360 px upward.
- All text is rendered as text, never as raw HTML (tested).

**Visual check:** screenshots at 1440 px, 1024 px and 390 px are in `docs/screenshots/`. They show the empty ticket,
a half-filled ticket, a result and the "None yet" state.

---

## 12. Privacy and security

| Measure | Where |
|---|---|
| The server binds only to `127.0.0.1`; this cannot be configured (tested) | `app/config.py` (`BIND_HOST`), `app/main.py` |
| Requests from other hosts are refused (defence in depth) | `local_only` middleware in `app/main.py` |
| Content Security Policy `default-src 'self'`; no external scripts, fonts or connections from the browser | `app/main.py` |
| A local Ollama URL must be `127.0.0.1` or `localhost`; any other URL is ignored | `load_settings` |
| Optional cloud mode: the key is sent only to the fixed `https://ollama.com`. It is never returned by the API and is stored with owner-only permissions. Release packages always ship an empty key file. | `app/config.py`, `scripts/build_release.py` |
| No free text goes to the model. Reviewer comments stay in SQLite. | `app/schemas.py`, `app/engine/ai.py` |
| All data stays in `userdata/claimcomposer.sqlite`; "Clear local data" deletes it after a confirmation | `app/storage.py` |

---

## 13. Installation and operation

The users are not developers, so double-clicking one file must be enough.

| | Start (portable) | Install | Uninstall |
|---|---|---|---|
| Windows | `START_ClaimComposer.bat` | `INSTALL_ClaimComposer.bat` | `UNINSTALL_ClaimComposer.bat` |
| macOS | `START_ClaimComposer.command` | `INSTALL_ClaimComposer.command` | `UNINSTALL_ClaimComposer.command` |
| Linux | `start_claimcomposer.sh` | `install_claimcomposer.sh` | `uninstall_claimcomposer.sh` |

**What the launcher does**

1. Checks free disk space and memory.
2. Lists what it will download, with sizes, and asks once: **Install with AI** or **Template mode only**.
3. Installs uv into the project folder.
4. Installs Python 3.12 through uv, without touching the system Python.
5. Installs the dependencies exactly as locked.
6. With AI: installs and starts Ollama, chooses the model by hardware, downloads it with visible progress, and tests
   it with a JSON Schema call.
7. Starts the server and opens the app in its own window.

Each finished step is skipped on the next start, so an interrupted setup continues safely. Errors give one
plain-language message, the next step and the path to `logs/setup.log`.

**Windows issues found in testing, and how they were solved**

- PowerShell 5.1 treated harmless messages from uv as fatal errors. A wrapper for native programs now handles this.
- A broken Python on the PATH was picked up. uv now uses only its own managed Python.
- Smart App Control blocked the unsigned `python.exe` in `.venv`. The launcher now falls back to:
  1. uv's managed Python;
  2. then an official python.org installation;
  3. then it offers to install Python 3.12 with winget.

`scripts/build_release.py` builds `dist/ClaimComposer-portable.zip`, without the environment, tools, logs or user
data.

---

## 14. Support for the evaluation

The paper evaluates the artefact with two focus groups: output quality and usability.

| Feature | What it records |
|---|---|
| Ticket log (always on) | The answers, the full result, the library hash, knowledge hash, mode, model and duration of every ticket |
| Events | Copy, a tone or language change, "Show sources", duplicate and new ticket, and every accepted AI rewording |
| **Review mode** (Settings) | Per proof: "Fits the rules?" (yes, no, unsure), "Would you use it?" (1–5) and a comment |
| **Usability mode** (Settings) | Time per question, number of back steps and time to the first copy; then the System Usability Scale (10 items, scored 0–100) at the end of a session |
| Exports | The full log or one ticket as JSON, CSV or Markdown; usability and SUS data as CSV |

**Traceability of AI wording.** The server saves a ticket with the template wording first. The AI rewording arrives a
few seconds later as events. When a ticket is read or exported, the wording the user *last saw* on each proof is
merged in:

- `sentence` holds the shown wording;
- `template_sentence` holds the template wording;
- `ai_adjusted` and `ai_model` record the AI's part;
- the ticket's `mode` becomes `ai`.

Reviews from the quality focus group can therefore be linked to the exact wording that was rated (tested in
`tests/test_ai.py`).

---

## 15. Verification

**Automated tests:** 146, all passing. Run them with `uv run pytest`.

| File | Tests | What they cover |
|---|---|---|
| `test_knowledge.py` | 7 | The loader validates 1,166 passages and 94 rules; all 323 basis quotes are found; the traps in the data are handled |
| `test_library.py` | 11 | All hard checks pass; coverage is complete; the "Don't say" list is built correctly; German placeholders match |
| `test_engine.py` | 12 | Routing; selection; no returned sentence matches its "Don't say" list; future law only produces notes; identical answers give identical results |
| `test_scenarios.py` with `scenarios.yaml` | 2 (15 scenarios) | The 12 acceptance scenarios of the brief, e.g. textile at 60 %, generic benefit with no evidence, bottle with the cap excluded, offsets for consumers and for businesses, biocide, lead-free electronics, vehicle CO2 data, net-zero target, detergent in 2026 and in 2030, figures without evidence, German output |
| `test_ai.py` | 21 | Against a fake Ollama: rewrites that add a number, drop a placeholder, add "sustainable", drop a clause, copy the example or contain non-Latin script are rejected; Factual never calls the AI; German is never translated; the test endpoint works; exports show the AI wording |
| `test_api.py` | 14 | API, storage, exports, review and SUS, security headers, no raw HTML, binding only to 127.0.0.1 |
| `test_cloud.py` | 23 | The optional cloud mode: the key file, the key never reaching another host, and errors such as 401, 402 and 429 |
| `test_launchers.py` | 8 | Syntax of the shell and PowerShell scripts, CRLF line endings for `.bat` files, executable bits, the release package without local state, the Windows fixes |

**Manual and end-to-end checks**

- Visual check in a real browser at three widths (section 11).
- A full install, start and uninstall on Linux.
- The real local AI end to end with `gemma4:e4b`:
  - "Test the AI" answered in 14.7 s;
  - a ticket's proofs appeared after 0.5 s, and both were reworded warmly within 37 s.

**Not tested:** Windows and macOS were not available. The launchers for both were only checked statically. The
Windows path was debugged with logs from the project owner's computer.

---

## 16. Log of design decisions

| # | Decision | Alternatives | Reason |
|---|---|---|---|
| D1 | Curated templates instead of generated sentences | Free generation with a language model, plus checks | Legal correctness must not depend on a probabilistic model. Templates can be reviewed once and reused, and results are reproducible. |
| D2 | Routing by explicit rule scope (audience, domain, channel, date) instead of semantic retrieval | Vector search over passages | The rules state where they apply, so explicit routing is exact and explainable. Similarity search could miss or add rules. |
| D3 | Trigger curation (banned, conditional with a lift, detector) | A plain phrase ban | A plain ban rejects useful sentences ("recycled" is a trigger of the recycled-content rules) and cannot express exceptions such as "EU Ecolabel only with a licence". |
| D4 | The same matcher for validation and "Don't say" | Separate lists | This guarantees that no recommended sentence contains a phrase from its own "Don't say" list. |
| D5 | "Why it fits" uses the rule's requirement text | An AI-written explanation | The requirement text is reviewed and fixed. A generated text added risk and latency without new information. |
| D6 | German texts curated in the library, with a "not yet reviewed" tag | AI translation at build time or at run time | Local models' translations were worse than the curated drafts. Curated text can be reviewed. |
| D7 | AI only for Warm or Short rewording, checked in code, with one retry and then the template | A larger AI role, or no AI | The AI still adds value for users (tone), with the smallest risk and latency. |
| D8 | `gemma4:e4b`, with `qwen3:4b-instruct` below 12 GB | `qwen3.5:4b`, `gpt-oss:20b`, others | Benchmark (section 10) |
| D9 | Proofs shown first, AI rewording afterwards | Waiting for the AI | Results appear in under a second. The AI is an improvement, not a dependency. |
| D10 | Local only, with no account or telemetry | A web service | Client claims can be confidential, and an offline tool can be used in focus groups. |
| D11 | Structured fact fields only, no free text | A free description of the product | Prevents prompt injection and unchecked claims, and keeps the input validatable. |
| D12 | Optional cloud mode kept but not recommended | Removing it | Built on request. It is useful where local hardware is too weak, given a paid plan. |

---

## 17. Limitations and threats to validity

- **Legal scope.** The legal content is only as complete and current as the knowledge base, whose status was checked
  on 18 November 2026. The knowledge base lists its own known gaps in `knowledge/README.md`. Examples: the CPC
  Common Understanding on old stock is missing, and the German CSRD transposition is still open. The app supports,
  and does not replace, legal review. This is why every result says "Human review required".
- **The library is not yet reviewed by an expert.** None of the 103 templates is marked `approved`, and no German text
  is marked `de_reviewed`. The templates were drafted from the knowledge base and curated during development.
- **Coverage is by rule, not by every real-world claim.** Some answer combinations return fewer than two sentences, or
  none, and the app then says so. Four rules are covered only by "Don't say".
- **The checks are lexical.** Word lists and stems can miss a change of meaning that uses only allowed words (e.g.
  "our" → "your"; this case is now caught by the content check, but similar ones may exist). They can also reject
  a correct rewrite: about one in four rewrites keeps the template wording. The AI is therefore restricted to style.
- **Small benchmark.** The benchmark used 12 rewrites per model on one CPU-only machine, with a single seed and at
  temperature 0. It supports a choice between models, not general claims about them. `gpt-oss:20b` was not tested.
- **Speed.** Without a graphics card, one rewrite takes about 8–40 s, so the AI rewording of a ticket can take up to
  a minute or two.
- **Platforms.** Windows and macOS were not tested on a real machine by the developer.
- **Evaluation data.** The focus-group results are not part of this document. The tooling to collect them is described
  in section 14.

---

## 18. Reproducing the results

```bash
uv sync --frozen
```

```bash
uv run pytest
```

```bash
uv run python scripts/build_library.py
```

```bash
uv run python scripts/analyse_benchmark.py
```

```bash
uv run python scripts/benchmark_tone.py gemma4:e4b qwen3:4b-instruct --out results.json
```

```bash
uv run python -m app.main --open
```

- The library build regenerates `topic_rules.json`, `dont_say.jsonl`, `COVERAGE.md` and `REVIEW.csv`. It fails if any
  hard check fails.
- The benchmark needs Ollama with the models pulled.
- Results are deterministic in template mode. In AI mode they are reproducible for the same model version, through
  `temperature: 0` and `seed: 42`.

---

## 19. Map of the files

```text
START_/INSTALL_/UNINSTALL_ClaimComposer.*   double-click launchers (Windows, macOS, Linux)
config.toml                                  settings (AI on/off, model, review and usability modes)
knowledge/                                   the supplied knowledge base, read-only
library/
  questionnaire.json                         questions, options, topics, fact fields
  templates.jsonl                            the 103 templates (source of truth)
  curation/                                  topic map, trigger status, lifts, German equivalents
  topic_rules.json, dont_say.jsonl,
  COVERAGE.md, REVIEW.csv                    generated by scripts/build_library.py
app/
  main.py, schemas.py, config.py, cli.py     server, API, settings, launcher helpers
  knowledge.py, library.py, library_checks.py
  engine/  context.py select.py fill.py validate.py evidence.py notes.py ai.py recommend.py
  ollama_client.py, model_pick.py            Ollama API; cloud model ranking
  prompts/                                   system prompt and the four tone prompts
  storage.py                                 SQLite, exports
  static/                                    HTML, CSS, JS, fonts
installer/                                   shared setup logic (shell, PowerShell), icons
scripts/                                     build_library, build_release, benchmark_tone, analyse_benchmark, visual_check
tests/                                       146 tests, fake Ollama, scenarios.yaml
docs/                                        this file, data contract, library guide, model choice,
                                             benchmark data, screenshots
```

---

## 20. Glossary

| Term | Meaning |
|---|---|
| Rule | One requirement from the knowledge base (e.g. P01: no generic environmental claims to consumers), with triggers, facts needed and a verified legal basis |
| Routing | Choosing the candidate rules from the answers (product segment, topic, audience, channel, date) |
| Template | A predefined sentence with placeholders, linked to rules and valid only for certain answers |
| Specificity | 1 to 3. How concrete a template is; figures and certificates are the most specific. |
| Lift | The condition under which a conditional trigger word may appear, e.g. "certified" only with a certificate |
| Proof slip | One recommendation in the UI |
| Mandatory statement | A sentence the law requires alongside a claim (e.g. the biocide safe-use sentence). It is appended automatically and never reworded. |
| Template mode | Results without AI, always complete |
| Warm change | The share of a Warm rewrite that differs from the original after removing a lead-in phrase |
