# Security Policy

## Supported Versions

Security fixes are provided on the latest release of the default branch (`main`).

## Reporting a Vulnerability

Please use GitHub’s **Security → Report a vulnerability** flow on this repository rather than opening a public issue. Include the plugin version, Omarchy version, and a minimal reproduction without personal Wrapped keys or session logs.

## Security Model & Controls

- **Unprivileged execution:** All QML and Python scripts run strictly as the desktop user with no root/Polkit elevation and no listening network sockets.
- **Plain-text QML UI:** Every text node inside the plugin uses `PlainText` (`textFormat: Text.PlainText`). Dynamic text passed to Omarchy-owned tooltips and notifications is sanitized to strip `<`, `>`, `&`, and control characters, with regression tests in `scripts/test_plugin.py`.
- **No shell interpolation:** All subprocess calls from QML (`Process`) and Python (`subprocess.run`/`Popen`) use explicit argument arrays without invoking a shell.
- **Explicit, bounded HTTPS downloads:** Downloading `wrapped-skill.zip` uses a fixed HTTPS URL (`https://wrappedbyadam.com/skill/wrapped-skill.zip`), a 30-second timeout, a 5 MB archive cap, a 20 MB extracted-size cap, path-traversal verification, and `py_compile` + JSON validation before installing scripts into `~/.local/state/omarchy/wrapped/wrapped-skill/`.
- **Strict upload verification gate:** `sync.py` refuses to upload unless `verify.py` prints `PASS`.
- **Private credential permissions:** Config, status, and Wrapped key/salt files are written atomically with `0600` permissions.
