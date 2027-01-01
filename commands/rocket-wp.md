---
description: Run a WP-CLI command on a Rocket.net site (dry-run destructive wp commands first).
---

# /rocket-wp

Run a WP-CLI command on a Rocket.net site via the hosting API.

Steps:
1. Identify the target site (ask if not given). Run `"${CLAUDE_PLUGIN_ROOT}/bin/rocket" sites list` if you need to find it.
2. Assess whether the WP-CLI command is read-only (option get, plugin list, user list) or potentially destructive (search-replace, plugin activate/deactivate, user create/delete, db reset).
3. For read-only commands, run directly: `"${CLAUDE_PLUGIN_ROOT}/bin/rocket" wpcli <site_id> -- <wp-cli-command>`.
4. For potentially destructive commands, present the exact command to the user for confirmation before running it. Then run with the confirmed command. Commands that lose data for good (`delete`, `db reset`, `db import`, a real `search-replace` and similar) are refused without `--yes`. Put it before the `--`: `wpcli <site_id> --yes -- db reset`. The refusal does not cover every write, so ask first in any case.
5. Report the WP-CLI output verbatim. The exit code is 1 when the output has an `Error:` line.
