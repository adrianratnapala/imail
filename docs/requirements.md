# imail Requirements

**Status:** Draft — MVP scope
**Last updated:** 2026-08-23

This document describes `imail` — an AI helper for Adrian's email, starting
with the minimum viable version: a bot that reads a manually-whitelisted subset
of Fastmail, produces a digest, tags messages, and delivers the digest back to
Adrian. Later scope (Gmail, Obsidian integration, richer agent tool use) is
noted but intentionally deferred.

AR: So tagging and digest are both in the MVP -- we will probalby narrow
AR: it down to one or the other, but let's talk a little about implementation
AR: before we get there.  In particular I am interested in how we select
AR: the amount of content that gets lumped into a single agent invocation
AR: and how we deal with context size.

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

MVP is a **Fastmail digest bot**: it reads whitelisted mail, produces a
digest, tags messages back on the Provider, and emails the digest to
Adrian. Gmail, Obsidian integration, and giving the Summarizer real-world
tools (calendar, web search, etc.) are explicitly out of scope for MVP —
see §9.

> REQ: MVP targets Fastmail only.
>
> Gmail access is not implemented in MVP, even though a Gmail MCP
> integration happens to be available in this environment. Nothing in this
> design should assume Fastmail is the only Provider `imail` will ever
> support, but nothing in MVP should require Gmail to work either.

## 4. Pipeline Architecture

> DEF: Driver
>
> The deterministic (non-Agent) component that owns all Provider
> credentials and orchestrates one processing run: querying the Provider
> for whitelisted Mail Items, invoking the Summarizer, validating its
> output, and performing all resulting Provider writes and Digest delivery.

> DEF: Summarizer
>
> The Agent the Driver invokes to turn a batch of whitelisted Mail Items
> into a Digest and a set of proposed Tags. The Summarizer runs with a
> deliberately minimized tool/permission surface (see §6) and has no
> direct Provider access of its own.

> DEF: Checkpoint
>
> A marker, persisted between runs, recording how much of a Provider's
> mail stream the Driver has already processed.

> DEF: Digest
>
> The human-readable summary the Summarizer produces from a batch of
> whitelisted Mail Items.

> DEF: Tag
>
> A label the Driver writes back to the Provider (as a JMAP keyword)
> reflecting `imail`'s categorization of a Mail Item.

> REQ: The Driver owns all Provider credentials.
>
> Only the Driver authenticates to the Provider. The Summarizer is never
> configured with, and never has a code path to obtain, Provider
> credentials.

> REQ: The Summarizer never has direct Provider access.
>
> The Summarizer receives Mail Item content as input and returns a Digest
> and proposed Tags as output; it does not call the Provider API itself.
> All writes (Tags, Digest delivery) are performed by the Driver, using the
> Summarizer's output only after that output is validated (§6).

> REQ: Processing is checkpointed and idempotent.
>
> Each Driver run processes "everything new since the last Checkpoint" and
> advances the Checkpoint only after a run completes successfully. Running
> the Driver twice over the same mail produces no duplicate Tags or
> duplicate Digest content.

> REQ: Correctness does not depend on scheduler sophistication.
>
> Because processing is checkpointed and idempotent, a missed or delayed
> run only delays when mail gets processed — it never loses mail or
> corrupts state. This means the choice of scheduler (plain cron, a
> systemd timer, etc. — see §7) is a latency/convenience decision, not a
> correctness requirement.

## 5. Provider Integration: Fastmail

Fastmail is accessed via **JMAP** (not IMAP), using a scoped API token
(bearer auth), not an account password or IMAP app password. JMAP was
chosen because its data model separates *mailbox membership* (folders)
from *keywords* (tags) much as Gmail separates messages from labels — a
good structural fit for writing categorization back as a Tag — and because
it allows fetching headers/metadata for a filtering pass without pulling
full bodies until a Mail Item is already known to be whitelisted.

> REQ: Fastmail is accessed via JMAP using a scoped API token.
>
> The token is created in Fastmail's own settings with the minimum scope
> `imail` needs (mail read/write). It is never a full account password.

For MVP, whitelisting is **manual and provider-side**: Adrian creates and
maintains folders and/or keywords in the Fastmail web UI, and the Driver
treats membership in those as the Whitelist. This avoids building any
custom filter logic for MVP, and keeps whitelist membership visible and
auditable in a UI Adrian already uses.

> REQ: Whitelist membership is manually authored, provider-side, for MVP.
>
> The Driver does not implement its own filtering logic (sender rules,
> content matching, etc.) in MVP. It queries Fastmail for Mail Items that
> already sit in Adrian-designated folders/keywords and treats that
> membership as the Whitelist directly.

> REQ: Whitelisted Mail Item bodies, not just headers, are retrieved.
>
> The Driver fetches full text bodies for Mail Items that pass the
> Whitelist, since a Digest over subject lines alone isn't a useful
> summary. (An early build iteration may temporarily work headers-only as
> a stepping stone — see §10 — but that is not the target design.)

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
> The Driver checks the Summarizer's output before acting on it — e.g. a
> proposed Tag must come from an allowed set of categories before the
> Driver writes it back to the Provider. Free-form Summarizer output is
> never passed straight through to a Provider write.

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
| `~/.config/imail/` | Non-secret configuration (which folders/keywords count as the Whitelist, Digest settings) and the Fastmail API token, kept in a restricted-permission file separate from the rest of config |
| `~/.local/state/imail/` | The Checkpoint, and other run bookkeeping/logs |
| `~/.local/share/imail/` | Generated output — e.g. Digests dumped locally during the evaluation phase described in §8 |

> REQ: Provider secrets are never stored in the version-controlled worktree.
>
> The Fastmail API token lives under `~/.config/imail/` (or is supplied via
> an environment file referenced by whatever launches the Driver), never
> committed to git, never logged in plaintext.

> REQ: Config, state, and generated data are kept in separate directories.
>
> `imail` does not mix its own configuration, its Checkpoint/run state, and
> its generated Digests in one undifferentiated directory.

## 8. Scheduling

The Driver runs as a **laptop cron job** — the `imail` container runs on
Adrian's laptop, not in a persistent hosted environment, so the Driver has
to tolerate the laptop being asleep or off for stretches. Per §4's
idempotent-Checkpoint requirement, this is a latency concern rather than a
correctness one: plain cron is sufficient for MVP, since a missed tick is
simply caught up on next run. A systemd user timer with `Persistent=true`
(or anacron) would reduce the delay after a long sleep, but is a tuning
decision, not a requirement, and is left open (§10).

Claude Code's own cloud routine scheduling (`CronCreate` and similar) was
considered and set aside for MVP: it runs Agent turns in a hosted sandbox
with no arbitrary local code and no Fastmail MCP integration, so it cannot
host the Driver as designed. It may become relevant later for
Agent-only steps that don't need Provider credentials.

## 9. Output & Delivery

> REQ: MVP delivers Digests to Adrian's own inbox.
>
> The "viable product" bar for MVP is: Digest content is emailed back to
> Adrian. Whether delivery uses JMAP `EmailSubmission` or plain SMTP is an
> implementation detail, deferred until this is actually built (§10).

Before that delivery path is wired up, the earliest build iterations are
expected to simply write Digests to `~/.local/share/imail/` for manual
review, so the summarization quality can be evaluated without spamming
Adrian's own inbox during development.

## 10. Deferred / Out of Scope for MVP

These are noted so they aren't silently forgotten, not because they're
decided:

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
  ruled out for MVP in §8, may be revisited for Agent-only steps.
- **Further container/chroot hardening** of the `imail` environment beyond
  Claude Code's own permission system — noted in §6 as a reasonable future
  step, not part of this document's scope.

## 11. Open Questions

Unlike §10, these are things MVP does need answers to, just not yet
decided:

- Exact Fastmail folder/keyword name(s) to use as the Whitelist — do
  suitable folders already exist, or do they need to be created?
- Whether the very first build iteration works headers-only before adding
  body retrieval, as a staged way of getting a skeleton pipeline working.
- The exact mechanism for scoping the headless Claude Code Summarizer's
  tool permissions (which CLI flags/config).
- Digest delivery mechanism: JMAP `EmailSubmission` vs SMTP.
- Cron vs. a systemd user timer (`Persistent=true`) for scheduling.
- The Tag/category taxonomy the Summarizer chooses from.
- Error handling / retry behavior on JMAP failures, and what happens to
  the Checkpoint if a run fails partway through.
- Digest cadence — daily, or tied to run frequency some other way?

## Appendix: Index of Definitions and Requirements

**Definitions:** Mail Item · Provider · Agent · Whitelist · Driver ·
Summarizer · Checkpoint · Digest · Tag

**Requirements:**
1. Agents never see unwhitelisted mail.
2. Deterministic code, not Agents, evaluates the Whitelist.
3. MVP targets Fastmail only.
4. The Driver owns all Provider credentials.
5. The Summarizer never has direct Provider access.
6. Processing is checkpointed and idempotent.
7. Correctness does not depend on scheduler sophistication.
8. Fastmail is accessed via JMAP using a scoped API token.
9. Whitelist membership is manually authored, provider-side, for MVP.
10. Whitelisted Mail Item bodies, not just headers, are retrieved.
11. The Summarizer's tool/permission surface is minimized.
12. Mail content is presented to the Summarizer as untrusted data.
13. The Summarizer's output is validated before use.
14. Provider secrets are never stored in the version-controlled worktree.
15. Config, state, and generated data are kept in separate directories.
16. MVP delivers Digests to Adrian's own inbox.
