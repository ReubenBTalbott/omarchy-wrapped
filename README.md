# Wrapped by Adam for Omarchy

An Omarchy shell plugin (`service` + `bar-widget`) for [Wrapped by Adam](https://wrappedbyadam.com) that passively records AI coding-agent plan limits, syncs multi-machine usage stats using native per-machine keys, and launches 7-day LLM privacy reviews directly from the bar.

![Bar widget preview](preview.png)

## Features

- **Zero-polling plan-limit tracking** — watches Omarchy’s built-in `omarchy.agents` usage state (`~/.local/state/omarchy/agents/usage/*.json`) and appends changed limit readings to `~/.config/agent-usage-export/tracker/limits.jsonl` using the documented stable v1 format. No extra polling daemon or duplicate provider API calls.
- **Auto & Manual sync modes** — starts in **Manual** mode by default (passive limit tracking active, uploads only when you click **Sync Numbers Now**). Switch to **Auto** in the popup for automatic weekly numbers-only syncs.
- **Native multi-machine sync (no SSH)** — supports Wrapped by Adam’s `WBA-…` code + `WBK-…` key. Each machine uploads independently into its own HMAC-authenticated slot, merges all linked machines locally after `verify.py PASS`, and refreshes merged totals from `GET https://wrappedbyadam.com/api/summary`.
- **One-click 7-day LLM privacy review** — launches a full 7-day text privacy review (`FULL.md`) in **T3 Code** (`t3 thread start`, focusing the window) with automatic fallback to **Omarchy’s default coding agent** (`omarchy agent prompt`), or choose either runner directly in the popup.
- **Omarchy native** — follows your Omarchy theme, animations (`Style.duration`), language catalog (`i18n/en.json`), and plain-text UI safety rules.

## Installation

Install from the Omarchy Plugin Marketplace or directly with `omarchy plugin add`:

```bash
omarchy plugin add https://github.com/ReubenBTalbott/omarchy-wrapped.git --enable
omarchy bar move reuben.wrapped --after omarchy.agents
```

## Setup

1. Start a Wrapped on [wrappedbyadam.com](https://wrappedbyadam.com) to get your `WBA-…` code and `WBK-…` key.
2. Click the gift icon (`󰊡`) in the bar → **Set Code & Key (Multi-Machine)** and paste either `WBA-… WBK-…` or the full prompt from the site.
   - Or via IPC:
     ```bash
     omarchy-shell reuben.wrapped configure "WBA-XXXXX-XXXXX WBK-XXXXXXXXXXXXXXXXXXXXXXXXXX"
     ```
3. Click **Sync Numbers Now** (or right-click the bar icon). On first sync, the plugin downloads and validates the official `wrapped-skill.zip` scripts from `https://wrappedbyadam.com/skill/wrapped-skill.zip` into `~/.local/state/omarchy/wrapped/wrapped-skill/`.
4. To link another Omarchy machine, click **Copy Link Prompt** on the first machine and paste it into **Set Code & Key** on the second machine.

## Dependencies

- Omarchy desktop shell (`omarchy-shell`) with `omarchy.agents` enabled for passive limit recording
- Python 3.8+ (standard library only — no pip packages required)
- Optional: [T3 Code](https://t3.codes) (`t3` CLI) for launching full 7-day LLM reviews in T3 Code (falls back automatically to `omarchy agent prompt`)
- Optional: `wl-copy` (included in Omarchy) for copying link prompts to clipboard

## Network & Privacy Disclosure

- **What is uploaded during a numbers sync:** Only de-identified numbers-only exports produced by `collect.py` (tokens, models, effort, timings, tool counts, list-price cost, and plan-limit readings) after `verify.py` prints `PASS`. No prompts, replies, code, or file paths are sent unless you explicitly click **Run Full LLM Review (7d)**.
- **Fixed HTTPS endpoints:** All network requests go strictly to `https://wrappedbyadam.com` (`skill/wrapped-skill.zip`, `/api/summary`, and `wrapped.py` upload endpoints) and `collect.py`’s public model price list.
- **Credentials storage:** Your `WBK-…` key and derived dedup salt are stored locally with `0600` permissions in `~/.config/agent-usage-export/wrapped/<CODE>.{key,salt}`. The raw key is never sent over the network (`wrapped.py` sends only an HMAC).
- **Background refresh behavior:** When configured with a Wrapped code, the service checks `GET https://wrappedbyadam.com/api/summary?code=<CODE>` (and `wrapped.py rebuild --if-stale` when keyed) once per hour to keep multi-machine numbers fresh. Periodic weekly uploads happen **only** if you switch **Sync mode** from **Manual** to **Auto**.

## IPC Commands

```bash
omarchy-shell reuben.wrapped status
omarchy-shell reuben.wrapped sync
omarchy-shell reuben.wrapped refresh
omarchy-shell reuben.wrapped record
omarchy-shell reuben.wrapped configure "WBA-... WBK-..."
omarchy-shell reuben.wrapped copyLink
omarchy-shell reuben.wrapped setMode auto|manual
omarchy-shell reuben.wrapped setRunner t3|omarchy
omarchy-shell reuben.wrapped fullReview
omarchy-shell reuben.wrapped updateScripts
```

## Removal

```bash
omarchy plugin remove reuben.wrapped --yes
```

To also remove local state, cached scripts, and recorded limit history:

```bash
rm -rf ~/.local/state/omarchy/wrapped ~/.config/agent-usage-export/wrapped
```

## Development & Tests

```bash
omarchy plugin validate ~/.config/omarchy/plugins/reuben.wrapped
python3 ~/.config/omarchy/plugins/reuben.wrapped/scripts/test_plugin.py -v
omarchy agent look plugin ~/.config/omarchy/plugins/reuben.wrapped
```

## License

[MIT](LICENSE)

> **Third-party scripts notice:** This repository does **not** include Adam Holter’s Wrapped by Adam scripts. On first sync (or via **Update Scripts**), the plugin downloads `wrapped-skill.zip` directly from `https://wrappedbyadam.com/skill/wrapped-skill.zip` into your local state directory (`~/.local/state/omarchy/wrapped/wrapped-skill/`). Those scripts are third-party software owned by Wrapped by Adam and are **not** covered by this repository’s MIT license.
