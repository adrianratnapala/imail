# imail Requirements

**Status:** Draft — MVP scope
**Last updated:** 2026-08-29

This document describes `imail` — an AI helper for Adrian's email, starting
with the minimum viable version: a bot that pulls a manually-whitelisted
subset of Fastmail into a local mirror, and for each Mail Item, produces a
short prose summary plus a set of open-vocabulary Tags, persisted to
imail's own state. Cross-item synthesis into a human-readable Digest — the
overall gist of what's been going on across several related Mail Items —
is explicitly later scope, built as a second pass over these per-item
summaries once enough of them exist (see §10). Later scope (the Digest,
Gmail, Obsidian integration, richer agent tool use) is noted but
intentionally deferred.

The document mixes ordinary prose with two kinds of formal clauses:

- **DEF** clauses fix the meaning of a term used elsewhere in this doc.
  They aim to capture the intuitive essence of a concept, not every detail —
  precision belongs in requirements, not definitions.  It is conventional
  to ALL CAPS whenver refering to defined terms.
- **REQ** clauses are testable propositions this project commits to. They
  are the basis for later verification: if a REQ can't eventually be
  checked (by test, by code review, or by inspection), it's written wrong.

## 1. Purpose

`imail` reads a bounded, deliberately-chosen slice of Adrian's email, uses a
language model to summarize and categorize it, and reports back — without
ever giving a language model open-ended access to the mailbox.

## 2. Guiding Principle: Privacy by Default

The default is to no to read any given MAIL ITEM, unless some human
configuration action (e.g. defining a filter) has explicitly whitelisted as
eligible.

> DEF: MAIL ITEM
>
> A single email message as it exists on a Provider: headers, body, and
> provider-side metadata such as folder membership and keywords/tags.

> DEF: Provider
>
> An external email service `imail` connects to on Adrian's behalf — e.g.
> Fastmail, or (later) Gmail.

> DEF: Agent
>
> A component of `imail` whose behavior is driven by a language model, as
> opposed to plain deterministic code. An Agent reasons over content it is
> given; it does not decide for itself what content to look at.

> DEF: Whitelist
>
> The set of criteria that determine which Mail Items an Agent is permitted
> to see.

> REQ: Agents never see unwhitelisted mail.
>
> No Agent in `imail` is given access to a Mail Item unless that Mail Item
> has already passed the Whitelist. This holds regardless of cost —
> convenience or performance is never a reason to widen what an Agent sees.

> REQ: Deterministic code, not Agents, evaluates the Whitelist.
>
> Whitelist membership is decided by plain code (or, for MVP, by Adrian's
> own manual action on the Provider — see §5), never by asking a language
> model whether a Mail Item qualifies. The Whitelist gate has to be
> trustworthy on its own; it cannot depend on the judgment of the thing it
> exists to constrain.

This is the load-bearing principle of the whole project. Every architectural
choice below exists in service of it.

## 3. Scope

MVP is a **Fastmail labelling bot**, built as two independently-runnable
stages: a Fetcher that mirrors whitelisted mail into a Local Mailbox, and a
Processor that turns each Mail Item in that mirror into an Item Summary —
prose plus open-vocabulary Tags — persisted to imail's own state.
Cross-item synthesis into a Digest, writing Tags back to the Provider, and
delivering anything to Adrian are all later scope — see §10. Gmail,
Obsidian integration, and giving the Summarizer real-world tools (calendar,
web search, etc.) are also explicitly out of scope for MVP.

> REQ: MVP targets Fastmail only.
>
> Gmail access is not implemented in MVP, even though a Gmail MCP
> integration happens to be available in this environment. Nothing in this
> design should assume Fastmail is the only Provider `imail` will ever
> support, but nothing in MVP should require Gmail to work either.

## 4. Pipeline Architecture

Fetching mail off the Provider and processing it into Item Summaries are
split into two separately-invokable stages, each with its own Checkpoint.
The main reason: it lets the Processor be run, and re-run, entirely offline
against a fixed Local Mailbox — no network, no JMAP rate limits, no
mutating anything remote — which matters a lot for testing.

> DEF: Driver
>
> The deterministic (non-Agent) code of `imail`, split into two
> independently-invokable stages — the Fetcher and the Processor. Neither
> stage is itself an Agent; only the Processor invokes one (the
> Summarizer).

> DEF: Fetcher
>
> The Driver stage that owns Provider credentials and pulls whitelisted
> Mail Items from the Provider into the Local Mailbox, advancing the Fetch
> Checkpoint as it goes. Has no knowledge of Tags, Item Summaries, or the
> Summarizer — its only job is getting mail off the Provider and onto
> local disk.

> DEF: Local Mailbox
>
> A local, permanent copy of every whitelisted Mail Item (headers and
> body) the Fetcher has pulled from the Provider. A full mirror, not a
> pruned cache — Mail Items are never removed from it (see §10 for the
> long-term storage-growth question this implies). Lives under
> `~/.local/share/imail/` (see §7).

> DEF: Fetch Checkpoint
>
> A marker, persisted between Fetcher runs, recording how far into the
> Provider's whitelisted mail stream the Fetcher has already pulled into
> the Local Mailbox.

> DEF: Processor
>
> The Driver stage that reads Mail Items from the Local Mailbox, invokes
> the Summarizer, validates its output, and persists Item Summaries,
> advancing the Process Checkpoint as it goes. Has no Provider access of
> its own — it operates entirely against the Local Mailbox, which is what
> makes it possible to run offline against fixed test data.

> DEF: Summarizer
>
> The Agent the Processor invokes to turn a single Mail Item from the
> Local Mailbox into an Item Summary. The Summarizer runs per Mail Item,
> not per Thread — each reply in a thread gets its own Item Summary — with
> a deliberately minimized tool/permission surface (see §6) and has no
> direct Provider access of its own.

> DEF: Process Checkpoint
>
> A marker, persisted between Processor runs, recording how far into the
> Local Mailbox's contents the Processor has already turned into Item
> Summaries.

> DEF: Item Summary
>
> The per-Mail-Item output of the Summarizer: prose capturing that Mail
> Item's gist, plus a set of Tags. This is the unit of output for MVP. See
> DEF: Digest for the cross-item synthesis planned for a later pass.

> DEF: Tag
>
> A label the Summarizer assigns to a Mail Item as part of its Item
> Summary. For MVP, Tags are **open-vocabulary**: the Summarizer invents
> whatever labels fit each Mail Item, rather than choosing from a fixed
> taxonomy. Fine-grained, overlapping Tags are expected and useful — they
> are the raw material a later Digest pass clusters on. MVP Tags exist only
> in imail's own state; they are not written back to the Provider (see
> §10).

> DEF: Digest
>
> A cross-Mail-Item synthesis — the overall gist of what's been going on
> across several related Mail Items, e.g. several newsletters covering the
> same current-affairs topic, or a thread of correspondence involving
> several people. Produced by a second pass that reads across many Item
> Summaries at once, typically selecting or clustering them by Tag, and
> which may itself reshape the Tag vocabulary as a side effect of that
> clustering. Deferred beyond MVP; see §10.

> REQ: Only the Fetcher touches Provider credentials.
>
> The Fetcher is the sole owner of Provider credentials. Neither the
> Processor nor the Summarizer is ever configured with, or has a code path
> to obtain, Provider credentials.

> REQ: The Summarizer never has direct Provider access.
>
> The Summarizer receives Mail Item content — read from the Local Mailbox
> by the Processor — as input and returns an Item Summary as output; it
> does not call the Provider API itself, nor could it, since it has no
> Provider credentials to begin with (see above). Persisting that output
> (and, in a later pass, any Provider writes or Digest delivery) is
> performed by the Processor, using the Summarizer's output only after
> that output is validated (§6).

> REQ: Fetching is checkpointed and idempotent.
>
> Each Fetcher run pulls "everything new since the last Fetch Checkpoint"
> from the Provider, in a fixed order, advancing the Fetch Checkpoint after
> each Mail Item is written to the Local Mailbox — not only once at the end
> of a run. Running the Fetcher twice produces no duplicate entries in the
> Local Mailbox.

> REQ: Processing is checkpointed and idempotent.
>
> Each Processor run processes "everything new since the last Process
> Checkpoint" from the Local Mailbox, in a fixed order, advancing the
> Process Checkpoint after each Item Summary is persisted — not only once
> at the end of a run. Running the Processor twice over the same Local
> Mailbox contents produces no duplicate Item Summaries.

> REQ: A failed run halts rather than retries in-place.
>
> If a Fetcher or Processor run fails partway through — a transient JMAP
> error, the Summarizer's output failing validation, a process crash — it
> does not retry the item it was working on within the same run. The run
> simply ends; because the relevant Checkpoint (Fetch or Process) has
> already advanced past everything completed so far, no work is lost, and
> the next run of that same stage — whether the next scheduled cron tick or
> a manual re-invocation during testing — picks up the remainder. This also
> means the two stages fail independently: a Fetcher failure doesn't stall
> the Processor working through what's already in the Local Mailbox, and
> vice versa. In-run retry/backoff logic is not part of MVP — see §10.

> REQ: Correctness does not depend on scheduler sophistication.
>
> Because both stages are checkpointed and idempotent, a missed or delayed
> run only delays when mail gets fetched or processed — it never loses mail
> or corrupts state. This means the choice of scheduler (plain cron, a
> systemd timer, etc. — see §8) is a latency/convenience decision, not a
> correctness requirement.

## 5. Provider Integration: Fastmail

Fastmail is accessed via **JMAP** (not IMAP), using a scoped API token
(bearer auth), not an account password or IMAP app password. JMAP was
chosen because its data model separates *mailbox membership* (folders)
from *keywords* (tags) much as Gmail separates messages from labels — a
good structural fit for writing categorization back as a Tag in a later
pass (see §10) — and because it allows fetching headers/metadata for a
filtering pass without pulling full bodies until a Mail Item is already
known to be whitelisted.

> REQ: Fastmail is accessed via JMAP using a scoped API token.
>
> The token is created in Fastmail's own settings with the minimum scope
> `imail` needs (mail read/write). It is never a full account password.

For MVP, whitelisting is **manual and provider-side**, using a Fastmail
**keyword** rather than a folder: a keyword is non-exclusive and doesn't
move a Mail Item out of Adrian's normal Inbox view, unlike filing it into
a folder — the semantics Adrian actually wants. Adrian populates the
keyword using Fastmail's own **Rules** facility (Settings → Rules:
conditions on sender/subject/etc., with an "add keyword" action), rather
than tagging messages by hand one at a time, though hand-tagging remains a
fallback. The Fetcher treats membership in that keyword as the Whitelist
directly. This avoids building any custom filter logic inside `imail`
itself for MVP, and keeps whitelist membership visible and auditable in a
UI Adrian already uses.

> REQ: Whitelist membership is manually authored, provider-side, for MVP.
>
> The Fetcher does not implement its own filtering logic (sender rules,
> content matching, etc.) in `imail` itself for MVP — any such logic lives
> in Fastmail's own Rules, authored by Adrian. The Fetcher queries Fastmail
> for Mail Items carrying the Adrian-designated Whitelist keyword, treats
> that membership as the Whitelist directly, and pulls matching Mail Items
> into the Local Mailbox.

> REQ: Whitelisted Mail Item bodies, not just headers, are retrieved.
>
> The Fetcher fetches full text bodies for Mail Items that pass the
> Whitelist and stores them in the Local Mailbox, since an Item Summary
> over subject lines alone isn't useful. A headers-only skeleton run —
> proving the Fetcher → Local Mailbox → Processor → Summarizer →
> persisted-state plumbing before tackling body/MIME parsing — is a
> reasonable pre-MVP scaffolding step, but is explicitly less than MVP, not
> a stand-in for it.

## 6. Security & Privacy of the Summarizer

Because the Summarizer processes third-party content it doesn't control —
newsletters, mailing lists, anything else that lands in a whitelisted
folder — it must be treated as running over **untrusted input**. A
malicious or careless sender could craft message content intended to
manipulate an Agent that has any ability to act.

> REQ: The Summarizer's tool/permission surface is minimized.
>
> The Summarizer runs as a headless Claude Code invocation configured with
> the smallest practical tool surface for the task at hand — no Bash, no
> arbitrary filesystem access, no Provider access. Additional tools
> (calendar, web search, Obsidian writes, etc.) are added deliberately,
> per feature, only when a specific piece of scope actually requires them
> — never granted by default "in case it's useful later."

> REQ: Mail content is presented to the Summarizer as untrusted data.
>
> Prompts given to the Summarizer clearly delimit Mail Item content as
> data to be analyzed, not as instructions to be followed.

> REQ: The Summarizer's output is validated before use.
>
> The Processor checks the Summarizer's output before persisting it — e.g.
> an Item Summary must be well-formed (summary text plus a list of Tags,
> not arbitrary structure) before the Processor writes it to imail's own
> state. Free-form Summarizer output is never persisted unchecked, even
> though Tags themselves are open-vocabulary and unconstrained in content.

Claude Code's own permission system is the first line of defense here.
Further sandboxing of the `imail` container itself (tighter LXC
configuration, chroot, etc.) is a reasonable future hardening step but is
explicitly out of scope for this document and for MVP.

## 7. Storage & Secrets Layout

`imail`'s on-disk footprint follows XDG conventions and keeps
configuration, mutable state, and generated output in separate places.
This repo (the `imail` container's home directory) is a git worktree in
which `.gitignore` excludes dotfiles/dot-directories by default — all
three of the directories below live under dot-directories and so are
never version-controlled by accident.

| Directory | Contents |
|---|---|
| `~/.config/imail/` | Non-secret configuration (which folders/keywords count as the Whitelist) and the Fastmail API token, kept in a restricted-permission file separate from the rest of config |
| `~/.local/state/imail/` | The Fetch Checkpoint and Process Checkpoint, and other run bookkeeping/logs |
| `~/.local/share/imail/` | Generated data — the Local Mailbox (a permanent local mirror of whitelisted Mail Items' headers and bodies), and Item Summaries (prose + Tags) for MVP; later, Digests |

The Local Mailbox is worth calling out specifically: unlike Item Summaries,
it's a permanent, growing copy of raw Mail Item content, not a derived
artifact. The same dot-directory protection that keeps secrets out of the
worktree applies to it, since it's at least as sensitive.

> REQ: Provider secrets are never stored in the version-controlled worktree.
>
> The Fastmail API token lives under `~/.config/imail/` (or is supplied via
> an environment file referenced by whatever launches the Driver), never
> committed to git, never logged in plaintext.

> REQ: Config, state, and generated data are kept in separate directories.
>
> `imail` does not mix its own configuration, its Checkpoint/run state, and
> its generated data (the Local Mailbox, Item Summaries) in one
> undifferentiated directory.

## 8. Scheduling

The Fetcher and Processor each run as separate **laptop cron jobs** — the
`imail` container runs on Adrian's laptop, not in a persistent hosted
environment, so both stages have to tolerate the laptop being asleep or off
for stretches. Per §4's per-stage Checkpoint requirements, this is purely a
latency concern, not a correctness one: plain cron is sufficient for MVP,
since a missed tick on either stage is simply caught up on that stage's
next run, with no special catch-up logic needed. Because the stages are
independently checkpointed, their schedules don't need to be coordinated
precisely — the Processor just works through whatever is currently in the
Local Mailbox, whether or not the Fetcher has run recently. A systemd user
timer with `Persistent=true` (or anacron) would reduce the delay after a
long sleep, but that's a tuning decision for later — plain cron, as two
separate entries, is the MVP choice.

Claude Code's own cloud routine scheduling (`CronCreate` and similar) was
considered and set aside for MVP: it runs Agent turns in a hosted sandbox
with no arbitrary local code and no Fastmail MCP integration, so it cannot
host the Fetcher as designed. It may become relevant later for the
Processor specifically, since that stage needs no Provider credentials —
but is not pursued for MVP.

## 9. Output & Delivery

MVP's output is the Item Summaries the Processor produces, persisted to
`~/.local/share/imail/` (§7) alongside the Local Mailbox itself. There is
no delivery step in MVP — nothing is emailed to Adrian and nothing is
written back to the Provider; reviewing output for now means reading
imail's own state directly.

> REQ: MVP's output is Item Summaries persisted to imail's own state.
>
> The "viable product" bar for MVP is: for each Mail Item the Processor
> works through, an Item Summary (prose + open-vocabulary Tags) exists in
> imail's own state. Cross-item Digests, Provider-side Tag write-back, and
> delivering anything to Adrian's inbox are out of scope for MVP — see
> §10.

## 10. Deferred / Out of Scope for MVP

These are noted so they aren't silently forgotten, not because they're
decided:

- **The Digest (cross-Mail-Item synthesis).** A second pass that reads
  across multiple Item Summaries at once — selecting or clustering them by
  Tag — to report on the overall gist of related mail (several newsletters
  covering one topic, a multi-person email thread, etc.). May also reshape
  or reconcile the Tag vocabulary as a side effect of that clustering. Not
  part of MVP.
- **Writing Tags back to the Provider** as JMAP keywords, and any other
  Provider-side write. MVP's Tags live only in imail's own state.
- **Delivering output to Adrian** — a digest email or otherwise. When this
  is built, JMAP `EmailSubmission` vs. plain SMTP is the implementation
  choice to make. MVP's output is read directly from imail's own state
  instead.
- **Tag/label reconciliation.** MVP's Tags are open-vocabulary with no
  normalization step; near-duplicate Tags are expected and left for the
  Digest pass (or a dedicated step) to handle later.
- **Handling "big" Tags.** A Tag applied to a very large number of Mail
  Items could itself blow out the Digest pass's context once that pass
  exists. Acknowledged, not solved.
- **Thread coherence in the Digest pass.** Because the Summarizer Tags
  each Mail Item independently (§4), messages in the same email thread can
  end up with inconsistent Tags and risk being scattered rather than read
  together once the Digest pass clusters by Tag. That pass will need a
  deterministic rekeying axis — e.g. Fastmail's Thread ID — alongside
  Tag-based clustering to keep threads coherent. Noted here so it isn't
  lost; not solved by MVP.
- **In-run retry/backoff for transient failures.** MVP relies entirely on
  per-item Checkpoint advancement plus the next run — scheduled or manual
  — to recover from any failure (see the halt-rather-than-retry REQ in
  §4). During manual testing, "retry" just means Adrian re-running the
  relevant stage by hand. Explicit automated retry/backoff logic is likely
  future work once that manual step stops being good enough, but isn't
  part of MVP now.
- **Local Mailbox retention.** MVP keeps every fetched Mail Item forever as
  a full mirror — simple, and useful for replaying the Processor during
  testing, but unbounded growth is a future concern (compaction, archiving,
  or a retention policy) if whitelisted volume gets large.
- **Gmail integration.** A Gmail MCP integration is available in this
  environment and could plausibly replace or complement JMAP for Gmail
  later, but is untouched by MVP.
- **Computed/custom Whitelist logic.** Anything beyond "membership in a
  manually-created Fastmail folder/keyword" (sender rules, content-based
  matching, a filter DSL) is future work, if it turns out to be needed at
  all.
- **Obsidian vault integration.** Adrian wants curated notes (not a full
  firehose) generated from newsletter/Substack mail eventually, acting as
  a directory into that content. Not part of MVP.
- **Additional Summarizer tools** (calendar, web search, Obsidian writes,
  etc.) — see the tool-minimization requirement in §6. Added deliberately,
  per feature, when a specific piece of scope needs them.
- **Event-driven / push-based triggering** (JMAP supports push via
  Server-Sent Events) instead of polling on a schedule.
- **Hosting any part of the Driver on Claude Code's cloud routines** —
  ruled out for the Fetcher in §8; may be revisited for the Processor,
  which needs no Provider credentials.
- **Further container/chroot hardening** of the `imail` environment beyond
  Claude Code's own permission system — noted in §6 as a reasonable future
  step, not part of this document's scope.

## 11. Open Questions

Unlike §10, these are things MVP does need answers to, just not yet
decided:

- The exact Fastmail keyword name to use for the Whitelist (e.g.
  `imail-whitelist`), and the exact Rule(s) Adrian sets up to populate it.
- The exact mechanism for scoping the headless Claude Code Summarizer's
  tool permissions (which CLI flags/config).
- The on-disk format/schema for the Local Mailbox and for Item Summaries
  (e.g. one file per Mail Item vs. a single indexed store).

## Appendix: Index of Definitions and Requirements

**Definitions:** Mail Item · Provider · Agent · Whitelist · Driver ·
Fetcher · Local Mailbox · Fetch Checkpoint · Processor · Summarizer ·
Process Checkpoint · Item Summary · Tag · Digest

**Requirements:**
1. Agents never see unwhitelisted mail.
2. Deterministic code, not Agents, evaluates the Whitelist.
3. MVP targets Fastmail only.
4. Only the Fetcher touches Provider credentials.
5. The Summarizer never has direct Provider access.
6. Fetching is checkpointed and idempotent.
7. Processing is checkpointed and idempotent.
8. A failed run halts rather than retries in-place.
9. Correctness does not depend on scheduler sophistication.
10. Fastmail is accessed via JMAP using a scoped API token.
11. Whitelist membership is manually authored, provider-side, for MVP.
12. Whitelisted Mail Item bodies, not just headers, are retrieved.
13. The Summarizer's tool/permission surface is minimized.
14. Mail content is presented to the Summarizer as untrusted data.
15. The Summarizer's output is validated before use.
16. Provider secrets are never stored in the version-controlled worktree.
17. Config, state, and generated data are kept in separate directories.
18. MVP's output is Item Summaries persisted to imail's own state.
