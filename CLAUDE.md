# CLAUDE.md

Conventions for `docs/requirements.md` and any future formal spec documents
in this project, and general project workflow rules.

## Git workflow

Never run `git push` without an explicit, per-instance instruction from
Adrian. Commits are fine to create autonomously as work lands; pushing
them to the shared GitHub remote is not — always wait to be asked, every
time, even if a push was just approved for the previous commit.

## Requirements-document format

Formal spec documents mix free-form prose with two kinds of blockquote
clauses:

- `> DEF: NAME` — fixes the meaning of a term used elsewhere in the doc.
  Definitions capture the intuitive essence of a concept, not every edge
  case; precision belongs in requirements, not definitions.
- `> REQ: <short propositional sentence>` — a testable commitment the
  project makes, checkable by test. If a commitment can't be tested, it
  isn't a REQ — fold it into the surrounding prose instead.

Prose carries the explanation, context, and structure around these clauses
— a document that's just a list of DEF/REQ clauses is unreadable. Reserve
DEF for project-specific vocabulary, not industry-standard terms that don't
need redefining. Reserve REQ for genuinely load-bearing, testable
commitments, not every incidental detail. End such documents with an
appendix indexing all DEF/REQ clauses, for scannability.

Write a REQ's body in Gherkin-like Given/When/Then steps — not strict
Gherkin, just the same behaviour-driven shape — rather than free prose,
since that's what makes "checkable by test" concrete rather than aspirational.
When a REQ corresponds to exactly one automated test, keep the header a
short prose sentence, but phrase it so the test's name can be mechanically
derived from it: lowercase the sentence, join words with underscores,
strip punctuation, and prepend `test_` — e.g. `> REQ: Get email returns
record.` names `test_get_email_returns_record`. An inline `code span`
naming a literal identifier (a JMAP property name, say) keeps its exact
source casing rather than being lowercased, e.g. `> REQ: Query whitelisted
ids sends \`hasKeyword\` filter and returns ids.` names
`test_query_whitelisted_ids_sends_hasKeyword_filter_and_returns_ids`. This
keeps the header readable prose while still pointing unambiguously at the
one test that verifies it, in either direction, with a grep. A REQ
covering several closely-related behaviours that are each verified by
their own separate test should be split into one REQ per test rather than
forced into a many-to-one mapping.

## Capitalization of defined terms

Whenever a defined term is used in prose — including before its own DEF
clause appears later in the doc — write it capitalized so it reads as
distinct from an ordinary English word that happens to share the name. See
below for the two capitalization styles, depending on what kind of term it
is.

## Process names vs. thing names

A defined term names either a **process** or a **thing**:

- A **process** (something the system *does*) gets a process-describing
  name written ALL CAPS — e.g. FETCHING, PROCESSING, SUMMARIZATION — not an
  agent noun for whatever performs it (avoid "the Fetcher", "the
  Processor", "the Summarizer"). The emphasis belongs on the activity, not
  on reifying a component that carries it out; naming a component commits
  the requirements doc to an architecture (module boundaries, class names)
  it shouldn't be deciding yet. A gerund (-ing: FETCHING, PROCESSING) is
  the default, but an -ation-style action noun (SUMMARIZATION) is fine too
  when it reads more naturally — the rule is about naming the activity
  rather than the actor, not strict adherence to the -ing form.
- A **thing** (data, an artifact, a marker) gets an ordinary capitalized
  noun — e.g. Local Mailbox, Fetch Checkpoint, Item Summary, Label.

When a requirement needs to talk about "whatever code carries out
FETCHING", say exactly that in lowercase prose, rather than promoting it to
a new proper noun.

## Word choice: "mechanistic" over "deterministic"

Default to describing `imail`'s non-Agent code as **mechanistic** rather
than **deterministic**. Reserve "deterministic" for the rare case where the
point being made is specifically about reproducibility or the absence of
randomness — not just "this is a fixed procedure, not an Agent's
judgment call," which is the usual thing being said and is what
"mechanistic" captures.

## Section cross-references

Don't reference other sections by number (`§3`, "see §8"). Section numbers
shift as a document evolves and silently go stale. Link to the section's
heading instead, using a markdown anchor and the heading text as the link
label, e.g. `[Provider Integration: Fastmail](#3-provider-integration-fastmail)`.

GitHub-flavored anchors are the heading text lowercased, punctuation
stripped, and spaces turned into hyphens. Avoid `&` and `/` in heading text
specifically — stripping them leaves a double space behind (from "A & B"
or "A / B"), which GitHub's algorithm turns into a double hyphen (`a--b`),
easy to get wrong by hand. Write "and" instead.
