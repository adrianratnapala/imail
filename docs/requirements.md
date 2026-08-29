# imail Requirements

**Status:** Draft — MVP scope
**Last updated:** 2026-08-29

`imail` is an AI helper for Adrian's email. Its guiding principle is
**privacy by default**: a language model is never given open-ended access
to the mailbox. Only Mail Items that pass an explicitly, manually-authored
Whitelist are ever seen by an Agent; deterministic (non-Agent) code — never
a model's own judgment — decides what passes the Whitelist, moves mail
into and out of `imail`'s own storage, and (eventually) writes results back
to the Provider. Agents themselves only ever touch that local storage and
its locally-derived outputs, never the Provider directly.

This document formalizes that architecture and the MVP it currently
targets: mirroring a manually-whitelisted subset of Fastmail locally, then
turning each Mail Item in that mirror into a short prose summary plus a set
of open-vocabulary Tags. Cross-item synthesis into a human-readable Digest
— the overall gist of what's been going on across several related Mail
Items — is later scope, built as a second pass over these per-item
summaries once enough of them exist (§8). Gmail, Obsidian integration, and
richer Agent tool use are later scope too, noted in §8 but intentionally
deferred.

The document mixes prose with `DEF` and `REQ` blockquote clauses; see
`CLAUDE.md` for what they mean and for the capitalization conventions used
throughout (ALL CAPS for a defined *process*, Capitalized for a defined
*thing*).

## 1. How It Works

Before the formal definitions in §2, here's the pipeline in plain terms.

Adrian marks the mail he wants `imail` to see by hand, in Fastmail: a
**Rule** (Settings → Rules) adds a designated **keyword** — not a folder —
to matching messages. A keyword is non-exclusive and doesn't move a message
out of his normal Inbox view, unlike filing it into a folder, which is the
semantics he actually wants. That keyword *is* the Whitelist for MVP: it's
the only thing that decides what `imail` is allowed to touch, and it's
authored by Adrian, not computed by `imail`.

`imail` connects to Fastmail over **JMAP** (not IMAP), using a scoped API
bearer token. FETCHING is the deterministic process that walks the
Whitelist keyword via JMAP and copies each matching Mail Item — headers and
body — into a permanent Local Mailbox on disk. FETCHING is also the only
process with Provider credentials at all: nothing downstream of it can
reach Fastmail.

PROCESSING is the deterministic process that walks the Local Mailbox, and
for each Mail Item invokes SUMMARIZING — an Agent step — to produce an Item
Summary: prose plus a set of open-vocabulary Tags. SUMMARIZING never
touches the Provider; its only input is a single Mail Item already sitting
in the Local Mailbox, handed to it by PROCESSING.

So the Provider only ever sees two kinds of touch from `imail`: manual
filtering (Adrian's Rules, deciding the Whitelist) and, eventually, a
mechanical write-back of Tags as keywords (§8, not built yet). Everything
in between — all Agent reasoning — happens against the Local Mailbox and
its locally-derived outputs, never against the Provider.

FETCHING and PROCESSING are independently-runnable, independently
checkpointed: each can be re-run without redoing or losing work, and
PROCESSING in particular can run entirely offline, replaying against a
fixed Local Mailbox — which matters for testing, since it's the stage most
likely to be iterated on.

## 2. Formal Pipeline & Definitions

> DEF: Mail Item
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
> own manual action on the Provider — see §3), never by asking a language
> model whether a Mail Item qualifies. The Whitelist gate has to be
> trustworthy on its own; it cannot depend on the judgment of the thing it
> exists to constrain.

> DEF: Local Mailbox
>
> A local, permanent copy of every whitelisted Mail Item (headers and
> body) FETCHING has pulled from the Provider. A full mirror, not a pruned
> cache — Mail Items are never removed from it (see §8 for the long-term
> storage-growth question this implies). Lives under `~/.local/share/imail/`
> (see §5).

> DEF: Fetch Checkpoint
>
> A marker, persisted between FETCHING runs, recording how far into the
> Provider's whitelisted mail stream FETCHING has already pulled into the
> Local Mailbox.

> DEF: FETCHING
>
> The deterministic process that pulls each Mail Item passing the Whitelist
> off the Provider via JMAP and writes it into the Local Mailbox, advancing
> the Fetch Checkpoint as it goes. The only process with Provider
> credentials; has no knowledge of Tags, Item Summaries, or SUMMARIZING.

> DEF: Process Checkpoint
>
> A marker, persisted between PROCESSING runs, recording how far into the
> Local Mailbox's contents PROCESSING has already turned into Item
> Summaries.

> DEF: PROCESSING
>
> The deterministic process that walks the Local Mailbox, invokes
> SUMMARIZING once per Mail Item, validates its output, and persists the
> result as an Item Summary, advancing the Process Checkpoint as it goes.
> Has no Provider access of its own — operates entirely against the Local
> Mailbox, which is what makes it possible to run offline against fixed
> test data.

> DEF: SUMMARIZING
>
> The Agent step PROCESSING invokes once per Mail Item — not per Thread;
> each reply in a thread gets its own Item Summary — to turn that Mail Item
> into an Item Summary. Runs with a deliberately minimized tool/permission
> surface (§4) and no direct Provider access of its own.

> DEF: Item Summary
>
> The per-Mail-Item output of SUMMARIZING: prose capturing that Mail Item's
> gist, plus a set of Tags. This is the unit of output for MVP. See DEF:
> Digest for the cross-item synthesis planned for a later pass.

> DEF: Tag
>
> A label SUMMARIZING assigns to a Mail Item as part of its Item Summary.
> For MVP, Tags are **open-vocabulary**: SUMMARIZING invents whatever
> labels fit each Mail Item, rather than choosing from a fixed taxonomy.
> Fine-grained, overlapping Tags are expected and useful — they are the raw
> material a later Digest pass clusters on. MVP Tags exist only in imail's
> own state; they are not written back to the Provider (see §8).

> DEF: Digest
>
> A cross-Mail-Item synthesis — the overall gist of what's been going on
> across several related Mail Items, e.g. several newsletters covering the
> same current-affairs topic, or a thread of correspondence involving
> several people. Produced by a second pass that reads across many Item
> Summaries at once, typically selecting or clustering them by Tag, and
> which may itself reshape the Tag vocabulary as a side effect of that
> clustering. Deferred beyond MVP; see §8.

> REQ: Provider credentials are confined to FETCHING.
>
> FETCHING is the sole owner of Provider credentials in `imail`. Neither
> PROCESSING nor SUMMARIZING is ever configured with, or has a code path to
> obtain, Provider credentials.

> REQ: SUMMARIZING never has direct Provider access.
>
> SUMMARIZING receives a single Mail Item's content — read from the Local
> Mailbox by PROCESSING — as input, and returns an Item Summary as output;
> it does not call the Provider API itself, nor could it, since it has no
> Provider credentials to begin with (see above). Persisting that output
> (and, in a later pass, any Provider writes or Digest delivery) is
> performed by PROCESSING, using SUMMARIZING's output only after that
> output is validated (§4).

> REQ: FETCHING is checkpointed and idempotent.
>
> Each FETCHING run pulls everything new since the last Fetch Checkpoint
> from the Provider, in a fixed order, advancing the Fetch Checkpoint after
> each Mail Item is written to the Local Mailbox — not only once at the end
> of a run. Running FETCHING twice produces no duplicate entries in the
> Local Mailbox.

> REQ: PROCESSING is checkpointed and idempotent.
>
> Each PROCESSING run processes everything new since the last Process
> Checkpoint from the Local Mailbox, in a fixed order, advancing the
> Process Checkpoint after each Item Summary is persisted — not only once
> at the end of a run. Running PROCESSING twice over the same Local
> Mailbox contents produces no duplicate Item Summaries.

> REQ: A failed run halts rather than retries in-place.
>
> If a FETCHING or PROCESSING run fails partway through — a transient JMAP
> error, SUMMARIZING's output failing validation, a process crash — it does
> not retry the item it was working on within the same run. The run simply
> ends; because the relevant Checkpoint has already advanced past
> everything completed so far, no work is lost, and the next run of that
> same process — whether the next scheduled cron tick or a manual
> re-invocation during testing — picks up the remainder. This also means
> FETCHING and PROCESSING fail independently: a FETCHING failure doesn't
> stall PROCESSING working through what's already in the Local Mailbox, and
> vice versa. In-run retry/backoff logic is not part of MVP — see §8.

> REQ: Correctness does not depend on scheduler sophistication.
>
> Because both FETCHING and PROCESSING are checkpointed and idempotent, a
> missed or delayed run only delays when mail gets fetched or processed —
> it never loses mail or corrupts state. This means the choice of scheduler
> (plain cron, a systemd timer, etc. — see §6) is a latency/convenience
> decision, not a correctness requirement.

## 3. Provider Integration: Fastmail

§1 already covers what connects to Fastmail and how the Whitelist gets
populated; this section pins down the specific technical choices as REQs.

Fastmail's JMAP model separates *mailbox membership* (folders) from
*keywords* (tags), much as Gmail separates messages from labels — the same
separation that lets FETCHING treat a keyword as the Whitelist without
touching folder structure, and that will let a later pass write Tags back
as keywords too (§8). JMAP also allows fetching headers/metadata for a
filtering pass before pulling full bodies, which is relevant to the
pre-MVP scaffolding step noted below.

> REQ: MVP targets Fastmail only.
>
> Gmail access is not implemented in MVP, even though a Gmail MCP
> integration happens to be available in this environment. Nothing in this
> design should assume Fastmail is the only Provider `imail` will ever
> support, but nothing in MVP should require Gmail to work either.

> REQ: Fastmail is accessed via JMAP using a scoped API token.
>
> The token is created in Fastmail's own settings with the minimum scope
> `imail` needs (mail read/write). It is never a full account password.

> REQ: Whitelist membership is manually authored, provider-side, for MVP.
>
> FETCHING does not implement its own filtering logic (sender rules,
> content matching, etc.) in `imail` itself for MVP — any such logic lives
> in Fastmail's own Rules, authored by Adrian. FETCHING queries Fastmail
> for Mail Items carrying the Adrian-designated Whitelist keyword and
> treats that membership as the Whitelist directly.

> REQ: Whitelisted Mail Item bodies, not just headers, are retrieved.
>
> FETCHING fetches full text bodies for whitelisted Mail Items and stores
> them in the Local Mailbox, since an Item Summary over subject lines alone
> isn't useful. A headers-only skeleton run — proving the
> FETCHING → Local Mailbox → PROCESSING → SUMMARIZING → persisted-state
> plumbing before tackling body/MIME parsing — is reasonable pre-MVP
> scaffolding, but is explicitly less than MVP, not a stand-in for it.

## 4. Security & Privacy of SUMMARIZING

SUMMARIZING processes third-party content it doesn't control — newsletters,
mailing lists, anything else that lands in the Whitelist — so it must be
treated as running over **untrusted input**: a malicious or careless
sender could craft message content intended to manipulate an Agent that
has any ability to act. §2 already keeps SUMMARIZING off the Provider
entirely; this section covers what's needed on top of that.

> REQ: SUMMARIZING's tool/permission surface is minimized.
>
> SUMMARIZING runs as a headless Claude Code invocation configured with the
> smallest practical tool surface for the task at hand — no Bash, no
> arbitrary filesystem access, no Provider access. Additional tools
> (calendar, web search, Obsidian writes, etc.) are added deliberately, per
> feature, only when a specific piece of scope actually requires them —
> never granted by default "in case it's useful later."

> REQ: Mail content is presented to SUMMARIZING as untrusted data.
>
> Prompts given to SUMMARIZING clearly delimit Mail Item content as data to
> be analyzed, not as instructions to be followed.

> REQ: SUMMARIZING's output is validated before use.
>
> PROCESSING checks SUMMARIZING's output before persisting it — e.g. an
> Item Summary must be well-formed (summary text plus a list of Tags, not
> arbitrary structure) before PROCESSING writes it to imail's own state.
> Free-form output is never persisted unchecked, even though Tags
> themselves are open-vocabulary and unconstrained in content.

Claude Code's own permission system is the first line of defense here.
Further sandboxing of the `imail` container itself (tighter LXC
configuration, chroot, etc.) is a reasonable future hardening step but is
explicitly out of scope for this document and for MVP.

## 5. Storage & Secrets Layout

`imail`'s on-disk footprint follows XDG conventions and keeps
configuration, mutable state, and generated output in separate places.
This repo (the `imail` container's home directory) is a git worktree in
which `.gitignore` excludes dotfiles/dot-directories by default — all
three of the directories below live under dot-directories and so are
never version-controlled by accident.

| Directory | Contents |
|---|---|
| `~/.config/imail/` | Non-secret configuration (which Fastmail keyword counts as the Whitelist) and the Fastmail API token, kept in a restricted-permission file separate from the rest of config |
| `~/.local/state/imail/` | The Fetch Checkpoint and Process Checkpoint, and other run bookkeeping/logs |
| `~/.local/share/imail/` | Generated data — the Local Mailbox (a permanent local mirror of whitelisted Mail Items' headers and bodies), and Item Summaries (prose + Tags) for MVP; later, Digests |

The Local Mailbox is worth calling out specifically: unlike Item Summaries,
it's a permanent, growing copy of raw Mail Item content, not a derived
artifact. The same dot-directory protection that keeps secrets out of the
worktree applies to it, since it's at least as sensitive.

> REQ: Provider secrets are never stored in the version-controlled worktree.
>
> The Fastmail API token lives under `~/.config/imail/` (or is supplied via
> an environment file referenced by whatever launches FETCHING), never
> committed to git, never logged in plaintext.

> REQ: Config, state, and generated data are kept in separate directories.
>
> `imail` does not mix its own configuration, its Checkpoint/run state, and
> its generated data (the Local Mailbox, Item Summaries) in one
> undifferentiated directory.

## 6. Scheduling

FETCHING and PROCESSING each run as separate **laptop cron jobs** — the
`imail` container runs on Adrian's laptop, not in a persistent hosted
environment, so both have to tolerate the laptop being asleep or off for
stretches. Per §2's checkpoint requirements, this is purely a latency
concern, not a correctness one: plain cron is sufficient for MVP, since a
missed tick on either process is simply caught up on its next run, with no
special catch-up logic needed. Because the two are independently
checkpointed, their schedules don't need to be coordinated precisely —
PROCESSING just works through whatever is currently in the Local Mailbox,
whether or not FETCHING has run recently. A systemd user timer with
`Persistent=true` (or anacron) would reduce the delay after a long sleep,
but that's a tuning decision for later — plain cron, as two separate
entries, is the MVP choice.

Claude Code's own cloud routine scheduling (`CronCreate` and similar) was
considered and set aside for MVP: it runs Agent turns in a hosted sandbox
with no arbitrary local code and no Fastmail MCP integration, so it cannot
host FETCHING as designed. It may become relevant later for PROCESSING
specifically, since that process needs no Provider credentials — but is
not pursued for MVP.

## 7. Output & Delivery

MVP's output is the Item Summaries PROCESSING produces, persisted to
`~/.local/share/imail/` (§5) alongside the Local Mailbox itself. There is
no delivery step in MVP — nothing is emailed to Adrian and nothing is
written back to the Provider; reviewing output for now means reading
imail's own state directly.

> REQ: MVP's output is Item Summaries persisted to imail's own state.
>
> The "viable product" bar for MVP is: for each Mail Item PROCESSING works
> through, an Item Summary (prose + open-vocabulary Tags) exists in
> imail's own state. Cross-item Digests, Provider-side Tag write-back, and
> delivering anything to Adrian's inbox are out of scope for MVP — see §8.

## 8. Deferred / Out of Scope for MVP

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
- **Thread coherence in the Digest pass.** Because SUMMARIZING tags each
  Mail Item independently (§2), messages in the same email thread can end
  up with inconsistent Tags and risk being scattered rather than read
  together once the Digest pass clusters by Tag. That pass will need a
  deterministic rekeying axis — e.g. Fastmail's Thread ID — alongside
  Tag-based clustering to keep threads coherent. Noted here so it isn't
  lost; not solved by MVP.
- **In-run retry/backoff for transient failures.** MVP relies entirely on
  per-item Checkpoint advancement plus the next run — scheduled or manual
  — to recover from any failure (see the halt-rather-than-retry REQ in
  §2). During manual testing, "retry" just means Adrian re-running the
  relevant process by hand. Explicit automated retry/backoff logic is
  likely future work once that manual step stops being good enough, but
  isn't part of MVP now.
- **Local Mailbox retention.** MVP keeps every fetched Mail Item forever as
  a full mirror — simple, and useful for replaying PROCESSING during
  testing, but unbounded growth is a future concern (compaction, archiving,
  or a retention policy) if whitelisted volume gets large.
- **Gmail integration.** A Gmail MCP integration is available in this
  environment and could plausibly replace or complement JMAP for Gmail
  later, but is untouched by MVP.
- **Computed/custom Whitelist logic.** Anything beyond "membership in a
  manually-created Fastmail keyword" (sender rules, content-based
  matching, a filter DSL) is future work, if it turns out to be needed at
  all.
- **Obsidian vault integration.** Adrian wants curated notes (not a full
  firehose) generated from newsletter/Substack mail eventually, acting as
  a directory into that content. Not part of MVP.
- **Additional SUMMARIZING tools** (calendar, web search, Obsidian writes,
  etc.) — see the tool-minimization requirement in §4. Added deliberately,
  per feature, when a specific piece of scope needs them.
- **Event-driven / push-based triggering** (JMAP supports push via
  Server-Sent Events) instead of polling on a schedule.
- **Hosting any part of `imail` on Claude Code's cloud routines** — ruled
  out for FETCHING in §6; may be revisited for PROCESSING, which needs no
  Provider credentials.
- **Further container/chroot hardening** of the `imail` environment beyond
  Claude Code's own permission system — noted in §4 as a reasonable future
  step, not part of this document's scope.

## 9. Open Questions

Unlike §8, these are things MVP does need answers to, just not yet
decided:

- The exact Fastmail keyword name to use for the Whitelist (e.g.
  `imail-whitelist`), and the exact Rule(s) Adrian sets up to populate it.
- The exact mechanism for scoping SUMMARIZING's tool permissions in a
  headless Claude Code invocation (which CLI flags/config).
- The on-disk format/schema for the Local Mailbox and for Item Summaries
  (e.g. one file per Mail Item vs. a single indexed store).

## Appendix: Index of Definitions and Requirements

**Definitions:** Mail Item · Provider · Agent · Whitelist · Local Mailbox ·
Fetch Checkpoint · FETCHING · Process Checkpoint · PROCESSING ·
SUMMARIZING · Item Summary · Tag · Digest

**Requirements:**
1. Agents never see unwhitelisted mail.
2. Deterministic code, not Agents, evaluates the Whitelist.
3. Provider credentials are confined to FETCHING.
4. SUMMARIZING never has direct Provider access.
5. FETCHING is checkpointed and idempotent.
6. PROCESSING is checkpointed and idempotent.
7. A failed run halts rather than retries in-place.
8. Correctness does not depend on scheduler sophistication.
9. MVP targets Fastmail only.
10. Fastmail is accessed via JMAP using a scoped API token.
11. Whitelist membership is manually authored, provider-side, for MVP.
12. Whitelisted Mail Item bodies, not just headers, are retrieved.
13. SUMMARIZING's tool/permission surface is minimized.
14. Mail content is presented to SUMMARIZING as untrusted data.
15. SUMMARIZING's output is validated before use.
16. Provider secrets are never stored in the version-controlled worktree.
17. Config, state, and generated data are kept in separate directories.
18. MVP's output is Item Summaries persisted to imail's own state.
