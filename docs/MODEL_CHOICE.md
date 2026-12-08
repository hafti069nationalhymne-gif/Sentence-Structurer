# Model choice for the local AI

## What the AI does

The AI has one job: when the user chooses **Tone: Warm** or **Tone: Short**, it rewords one finished proof sentence.
It never selects sentences, never touches the rules, facts or legal sources, never translates and never writes the
"Why it fits" text. With **Tone: Factual** it is not called at all.

Every rewrite is checked in code (`app/engine/ai.py`, `check_rewrite`) and discarded if it

- changes or drops a number, unit or placeholder such as `[X]`;
- drops a protected phrase (legal reference, scope or qualifier such as "not included", "Separate statement",
  a filled-in fact such as the part, scheme or certificate number);
- drops content: every content word of the original must still be there (catches lost clauses such as
  "depend on local facilities" or "through permanent carbon removals");
- adds environmental wording ("sustainable", "green", "better" …), a standard, label or certificate;
- copies wording from the prompt's example, contains non-Latin characters, or breaks a "Don't say" rule;
- is not shorter (Short), adds new words (Short), or is unchanged (Warm).

The model gets one retry with the reasons; after that the template wording is kept and the proof says why.

## Decision

| Computer (detected by `python -m app.cli choose-model`) | Model | Download |
|---|---|---|
| 12 GB of memory or more, or a graphics card with 6 GB | **`gemma4:e4b`** | 6.6 GB |
| less than 12 GB of memory | `qwen3:4b-instruct` | 2.5 GB |

The model can be changed in Settings or `chat_model` in `config.toml`. Calls use `POST /api/chat` with
`stream: false`, a JSON Schema in `format`, `temperature: 0`, `seed: 42`, `think: false`, `num_ctx: 4096`,
`num_predict: 300` and `keep_alive: 30m` (the server also loads the model when it starts).

## Why `gemma4:e4b`

Tested on 21 November and 7 December 2026 with Ollama 0.40.17 on a 4-core CPU without a graphics card, using
`scripts/benchmark_tone.py`: real proofs from the engine (recycled content on a textile label, packaging
recyclability, a company net-zero target), each in English and German, each reworded Warm and Short, with the app's
own prompts and checks.

**First round, six candidates** (all available in the Ollama library):

| Model | Accepted (of 12) | First try | German (of 6) | Median per rewrite | Warm change |
|---|---|---|---|---|---|
| `gemma4:e4b` | **10** | 6 | **5** | 18.1 s | 17 % |
| `qwen3.5:4b` | 9 | 4 | 4 | 23.2 s | 19 % |
| `qwen3:4b-instruct` | 9 | 7 | 4 | 12.4 s | 4 % |
| `gemma3:4b` | 7 | 3 | 4 | 21.9 s | 3 % |
| `llama3.2:3b` | 6 | 2 | 1 | 14.8 s | 8 % |
| `ministral-3:3b` | 4 | 2 | 2 | 15.5 s | 44 % |

*Warm change*: how much of an accepted Warm rewrite differs from the original after removing a lead-in such as
"Good to know:" (1 − word-sequence similarity, `difflib`). It shows whether the tone really changed or a friendly
phrase was only put in front of an unchanged sentence. `ministral-3:3b` scores high because the few rewrites it got
accepted were loose; most of its answers were rejected.

Reading the outputs mattered as much as the numbers:

- `qwen3.5:4b` changed the meaning once and still passed the checks at that time: "we aim to cut emissions"
  became "we aim to cut **your** Scope 1, 2 and 3 emissions".
- `qwen3:4b-instruct` wrote a Chinese character into a German word ("Zert之") and turned "2020" into "020"
  (both rejected); one accepted Short version had dropped "designed for material recycling" and the qualifier
  "Collection and recycling depend on local facilities". This led to the content check above.
- `gemma3:4b` could not make long sentences warmer at all ("unchanged") and dropped the scheme name in Short.
- `llama3.2:3b` and `ministral-3:3b` were weak in German and copied the prompt's example into other products.

**Final round with all checks in place:**

| Model | Accepted (of 12) | First try | German (of 6) | Median per rewrite | Warm change (mean, range) |
|---|---|---|---|---|---|
| **`gemma4:e4b`** | 9 | 6 | 5 | 13.5 s | **17 %** (12–28 %) |
| `qwen3:4b-instruct` | 10 | 8 | 6 | 13.4 s | 5 % (0–14 %) |

The raw results (every input, output, retry and rejection reason) are in `docs/evaluation/benchmark/`;
`uv run python scripts/analyse_benchmark.py` recomputes all tables in this section from them.

The last column decides it. For "Warm", `qwen3:4b-instruct` mostly put "Good to know:" in front of an unchanged
sentence, so the tone barely changed (which looks to a user as if the AI did nothing). `gemma4:e4b` really rewrites
in a warmer, direct voice and keeps every fact, for example:

> Original: The bottle body is designed for material recycling, assessed with a design-for-recycling assessment
> (no PPWR method adopted yet). Collection and recycling depend on local facilities.
>
> gemma4:e4b, Warm: Here is what we want you to know: we designed the bottle body for material recycling, which we
> assessed with a design-for-recycling assessment (no PPWR method adopted yet); remember that collection and
> recycling depend on your local facilities.

> Original: Net-zero target for Scope 1, 2 and 3 emissions by 2040: we aim to cut emissions by 90 % from 2020 levels,
> with an interim target of 50 % by 2030, and to neutralise residual emissions through permanent carbon removals. …
>
> gemma4:e4b, Warm: Here is what we are doing: we aim to cut our Scope 1, 2 and 3 emissions by 90 % from 2020 levels
> by 2040, with an interim target of 50 % by 2030, and we will neutralise residual emissions through permanent carbon
> removals. …

It is also the strongest in German among the candidates and needs no "thinking" overhead. Its cost is size: 6.6 GB on
disk and about 8 GB of memory while running, which is why computers with less than 12 GB of memory get
`qwen3:4b-instruct`: accurate and fast, good at Short, but its Warm versions are mild.

Rejected rewrites are expected and harmless: about one in four proofs keeps the template wording, mostly for long
sentences where a Short version would have to drop content. The proof then shows "Template wording kept" with the reason.

## Checking it on your computer

- **Settings > Test the AI** rewords a sample sentence and shows the model, the time and the result, or the reason it
  failed (Ollama not running, model missing, or the rewrite rejected and why).
- `uv run python scripts/benchmark_tone.py gemma4:e4b` repeats the benchmark (needs Ollama with the model pulled).
- On a CPU without a graphics card a rewrite takes about 8–40 s; the proofs appear at once and are reworded one by one.

## Not used: Ollama Cloud

An Ollama Cloud mode exists (`OLLAMA_API_KEY.txt`), but cloud chat calls need a paid Ollama plan, so the
recommended setup is the local model above.
