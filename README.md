# imail

Privacy-first AI email helper. FETCHING (pulls whitelisted Fastmail mail
into a local mirror) is implemented and running on a schedule; PROCESSING
and SUMMARIZATION are not yet built. See `docs/requirements.md` for the
full specification and design rationale.

This repo's root *is* `imail`'s `$HOME` — `~/.config/imail/`,
`~/.local/state/imail/`, `~/.local/share/imail/` all sit alongside the
tracked source, covered by `.gitignore`'s dotfile-exclusion rule. None of
that state is version-controlled, deliberately: secrets should never touch
git, and generated data (the Local Mailbox, Checkpoints) is a rebuildable
mirror, not a source of truth.

## Bootstrapping from a fresh container

Nothing below is captured anywhere except this checklist — losing the
container loses all of it.

1. **Get the code.**
   ```
   git clone git@github.com:adrianratnapala/imail.git ~
   ```

2. **Install dependencies.**
   ```
   cd ~ && uv sync
   ```

3. **Recreate the non-secret config.**
   ```
   mkdir -p ~/.config/imail && chmod 700 ~/.config/imail
   cp docs/config.example.toml ~/.config/imail/config.toml
   ```
   The defaults (`jmap_session_url`, `label = "imail"`) should already be
   right; edit only if either has actually changed.

4. **Recreate the Fastmail API token.** This is the one thing that's
   deliberately never in git, never pasted into an AI session, never
   anywhere but this one file. If you have it saved somewhere (a password
   manager, etc.), put it back yourself, outside of any AI session:
   ```
   $EDITOR ~/.config/imail/fastmail_token   # paste the token, save, no trailing junk
   chmod 600 ~/.config/imail/fastmail_token
   ```
   If you don't have it saved, generate a fresh one: Fastmail → Settings →
   Privacy & Security → Connected apps & API tokens → New API token →
   Type **JMAP** → Scopes **Read-only access** only (see
   `docs/requirements.md`, "Provider Integration: Fastmail" for why
   read-only is the correct scope for what FETCHING actually does). The
   old token, if it still exists, can be revoked once the new one's
   confirmed working.

5. **Reinstall the cron job.** Check `crontab -l` first — if it's not
   empty, don't blindly overwrite it.
   ```
   crontab <(cat <<'EOF'
   # imail FETCHING -- see docs/requirements.md, "Scheduling"
   0 */4 * * * /home/imail/scripts/imail-fetch-cron.sh >> /home/imail/.local/state/imail/cron.log 2>&1
   EOF
   )
   ```

6. **Let FETCHING rebuild the Local Mailbox.** The Fetch Checkpoint and
   Local Mailbox are gone too, and that's fine — they're a mirror of
   what's already on Fastmail, not the source of truth. The next run
   (scheduled, or `uv run imail-fetch` by hand) starts from "infinite
   past" and re-downloads everything currently in the Whitelist Mailbox.
   Expect the first run after a rebuild to be larger than usual; after
   that it's back to normal incremental behavior.

## What this checklist can't recover

- **The Fastmail API token itself**, if it was never saved outside this
  container — Fastmail only displays it once, at creation. Step 4 above
  covers generating a replacement.
- **Whatever provisioned the base container** — `uv`, `cron`,
  `flock`/util-linux, and `git` all need to already be present for the
  steps above to work. There's no Dockerfile or provisioning script for
  this container tracked in this repo as of this writing; if one exists
  elsewhere, it should be linked here.
