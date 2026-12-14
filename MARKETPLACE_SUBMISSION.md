# Omarchy Plugin Marketplace Submission

Prepared following [`omacom/omarchy-plugin-marketplace/SUBMISSION.md`](https://github.com/omacom/omarchy-plugin-marketplace/blob/main/SUBMISSION.md).

**Issue title:** `[Plugin]: Wrapped by Adam`

---

### Repository URL

https://github.com/ReubenBTalbott/omarchy-wrapped

### Category

Developer Tools

### Tags

ai, bar, quickshell

### Suggest a missing tag

_No response_

### Maintainer notes

Runs strictly unprivileged inside `omarchy-shell` (`service` + `bar-widget`) with no listening sockets, no SSH, and no shell interpolation. Defaults to Manual sync mode; periodic weekly uploads only run if the user switches to Auto mode. Watches `~/.local/state/omarchy/agents/usage/*.json` passively to append changed plan-limit readings to `~/.config/agent-usage-export/tracker/limits.jsonl`. Downloads the official `wrapped-skill.zip` over fixed HTTPS (`https://wrappedbyadam.com/skill/wrapped-skill.zip`) into `~/.local/state/omarchy/wrapped/wrapped-skill/` with timeout, archive/extracted size caps, path-traversal checks, and `py_compile`/JSON validation on first sync. Every plugin `Text` element uses `PlainText` (`textFormat: Text.PlainText`), dynamic tooltip/notification strings are markup-sanitized, and `scripts/test_plugin.py` enforces these checks.

### Submission checklist

- [x] The repository is public and contains installation and removal instructions.
- [x] I have documented the plugin license and any external dependencies.
- [x] I confirm that I own or have permission to submit this plugin and its preview assets.
- [x] The plugin does not overwrite user configuration without explicit consent.
- [x] I understand that approval is for listing and is not a security review.
