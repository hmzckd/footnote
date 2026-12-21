# 11. Embed the question as asked, without an instruction

Date: 2026-12-21

## Status

Accepted

## Context

Qwen3-Embedding's model card recommends putting a task description in front of a query
(`Instruct: <task>\nQuery:<question>`) and none in front of documents, and reports that this usually helps by a few
points. Since the first search step Footnote did so, with the instruction "Given a question, retrieve passages that
answer it", and `FOOTNOTE_QUERY_INSTRUCTION=` turned it off.

The first run with the real models ([docs/eval.md](../eval.md), `qwen3-embedding:0.6b` on Ollama 0.40.25, the 46
questions of [ADR 0008](0008-measure-retrieval-and-answers-on-a-fixed-question-set.md)) measured the opposite:

| Search | Recall@5 with the instruction | Recall@5 without |
|---|---|---|
| vector | 34% | 68% |
| hybrid | 76% | 88% |
| hybrid + rerank | 95% | 95% |

## Decision

The question is embedded as asked. `FOOTNOTE_QUERY_INSTRUCTION` is empty by default; setting it puts the
instruction in front of the question again, as before. The Colab notebook measures the instruction on every run, so
a new model or a new Ollama version that behaves as the model card says shows up in the numbers.

## Considered options

- **Keep the instruction because the model card recommends it.** The card describes the model, not our build of it
  behind Ollama, and our measurement disagrees by 34 points.
- **Write a better instruction.** Possible, but the cause is unknown: if the build does not handle the instruction
  as the model was trained, another wording does not help. Measuring wordings is cheap with the notebook and can come
  later.
- **Keep it, since reranked results are the same.** Reranking hides the difference only while the reranker works.
  When it is down or turned off, hybrid search is the answer, and there the instruction costs 12 points.

## Consequences

- Vector search finds about twice as many relevant chunks in the first five, and hybrid search without the reranker
  is 12 points better; the default path (hybrid with reranking) is unchanged.
- Nothing has to be embedded again: only questions are affected, documents never had an instruction.
- An existing `.env` that sets the old instruction keeps it; the variable has to be emptied there
  (`FOOTNOTE_QUERY_INSTRUCTION=`).
- We do not know why the instruction hurts. Until we do, the decision rests on one model build and 46 questions.
