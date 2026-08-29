# CLAUDE.md

Conventions for `docs/requirements.md` and any future formal spec documents
in this project.

## Requirements-document format

Formal spec documents mix free-form prose with two kinds of blockquote
clauses:

- `> DEF: NAME` — fixes the meaning of a term used elsewhere in the doc.
  Definitions capture the intuitive essence of a concept, not every edge
  case; precision belongs in requirements, not definitions.
- `> REQ: <short propositional sentence>` — a testable commitment the
  project makes. Each REQ should eventually be checkable by test, code
  review, or inspection; if it can't be, it's written wrong.

Prose carries the explanation, context, and structure around these clauses
— a document that's just a list of DEF/REQ clauses is unreadable. Reserve
DEF for project-specific vocabulary, not industry-standard terms that don't
need redefining. Reserve REQ for genuinely load-bearing, testable
commitments, not every incidental detail. End such documents with an
appendix indexing all DEF/REQ clauses, for scannability.

## Capitalization of defined terms

Whenever a defined term is used in prose — including before its own DEF
clause appears later in the doc — write it capitalized so it reads as
distinct from an ordinary English word that happens to share the name. See
below for the two capitalization styles, depending on what kind of term it
is.

## Gerunds for processes, nouns for things

A defined term names either a **process** or a **thing**:

- A **process** (something the system *does*) gets a gerund, written ALL
  CAPS — e.g. FETCHING, PROCESSING, SUMMARIZING — not an agent noun for
  whatever performs it (avoid "the Fetcher", "the Processor", "the
  Summarizer"). The emphasis belongs on the activity, not on reifying a
  component that carries it out; naming a component commits the
  requirements doc to an architecture (module boundaries, class names) it
  shouldn't be deciding yet.
- A **thing** (data, an artifact, a marker) gets an ordinary capitalized
  noun — e.g. Local Mailbox, Fetch Checkpoint, Item Summary, Tag.

When a requirement needs to talk about "whatever code carries out
FETCHING", say exactly that in lowercase prose, rather than promoting it to
a new proper noun.
