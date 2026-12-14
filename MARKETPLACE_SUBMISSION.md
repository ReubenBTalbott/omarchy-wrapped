# Omarchy Plugin Marketplace Submission Draft

Ready-to-submit details for `plugins.omarchy.org` / the Omarchy Plugin Marketplace submission form.

**Issue title:** `[Plugin]: Wrapped by Adam`

---

### Repository URL

https://github.com/ReubenBTalbott/omarchy-wrapped

### Category

Tools

### Tags

bar, agents, productivity

### Maintainer notes

- Runs completely unprivileged (`service` + `bar-widget`), with no listening sockets, no SSH, and no shell interpolation.
- Starts in **Manual** sync mode by default; periodic weekly uploads only run if the user explicitly switches to **Auto** mode.
- Watches Omarchy's built-in `~/.local/state/omarchy/agents/usage/*.json` files passively to append changed plan-limit readings to `~/.config/agent-usage-export/tracker/limits.jsonl` (zero polling).
- Downloads the official `wrapped-skill.zip` from `https://wrappedbyadam.com/skill/wrapped-skill.zip` into user state on first sync (enforcing HTTPS, timeouts, archive/extracted size caps, zip-slip checks, and Python/JSON validation) rather than redistributing third-party scripts in the repository.
- Every plugin text element uses `PlainText` (`textFormat: Text.PlainText`), dynamic tooltip/notification text is markup-sanitized, and `scripts/test_plugin.py` enforces these invariants.

### Submission checklist

- [x] The repository is public and contains installation and removal instructions.
- [x] I have documented the plugin license (MIT) and external dependencies.
- [x] I confirm that I own or have permission to submit this plugin and its preview assets.
- [x] The plugin does not overwrite user configuration without explicit consent.
- [x] I understand that approval is for listing and is not a security review.
