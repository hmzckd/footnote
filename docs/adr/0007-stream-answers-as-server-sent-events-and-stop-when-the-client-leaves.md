# 7. Stream answers as server-sent events, and stop the model when the client leaves

Date: 2026-12-20

## Status

Accepted

## Context

A local 8B model writes a few dozen tokens a second, so a 300-token answer takes many seconds. Waiting for all of
it before showing anything feels broken; showing words as they come feels fast. The sources are known before the
model starts, so a client can show them at once.

A user who closes the page should not leave the model writing an answer that nobody reads: a GPU busy with a
dead request is slower for everyone else.

## Decision

1. **`"stream": true` answers with server-sent events** (`text/event-stream`, `Cache-Control: no-cache`,
   `X-Accel-Buffering: no` so that a proxy does not hold the events back):
   - `sources`: the query id, `answerable`, `reranked` and the numbered sources, before the model is asked;
   - `delta`: `{"text": ...}` for every piece of text the model sends;
   - `done`: the same summary as the JSON answer (checked answer, citations, dropped citations, `grounded`,
     usage, stage timings including the time to the first token);
   - `error`: `{"code": "answer_failed", "detail": ...}` when the model fails after the stream has started.
2. **The search runs before the response starts.** A failed embedding or a missing key is still an ordinary
   `502`/`503` problem response; only failures of the chat model arrive as an `error` event, because the status
   line has already been sent.
3. **Deltas are the model's raw text; citations are checked when the stream ends.** `done.answer` is the checked
   text, which a client shows in place of what it has collected.
4. **An unanswerable question streams the fixed sentence** as one `delta`, so that a client that only shows deltas
   still shows it, and the model is not called.
5. **The model is read inside the response generator, never in a background task.** When the client disconnects,
   the server cancels the generator; the cancellation closes the HTTP stream to Switchyard, and Switchyard stops the
   upstream model (Switchyard SY-04). A test runs Footnote and a fake Switchyard on real sockets, reads the first
   word, hangs up, and checks that the fake stopped writing; the same test fails when the model is read in a
   background task.

## Consequences

- A client sees an answer with an invalid citation for a moment, until `done` replaces it.
- A stream that the client abandons is not stored in `queries`: nobody received the answer. The metrics step
  counts it.
- Server-sent events are one-way and plain HTTP, so they pass proxies and need no extra library; a client that
  wants to ask the next question sends a new request. WebSockets would add a second protocol for no gain here.
- Some proxies buffer responses regardless of `X-Accel-Buffering`; behind one of them the stream arrives at once
  at the end.
