---
name: rocket-site-lifecycle
description: "Create, clone, delete, lock, and transfer Rocket.net sites. Use when the user wants to provision a new site, duplicate one, remove one, lock a site, or transfer ownership. Covers async task polling for create and clone."
---

# Rocket.net site lifecycle

Covers the full lifecycle of a Rocket.net site from creation through deletion or transfer.

## Read before you change

Always fetch current state before any mutation:

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" sites list
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" sites get <site_id>
```

## Create a site

Requires --name, --location (a numeric id), --admin-username, and --admin-email. The new site id is returned immediately; creation finishes in the background, so --wait is not used for create.

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" site create --name "My Site" --location <id> --admin-username admin --admin-email you@example.com
```

Optional flags: --admin-password (auto-generated if omitted), --install-plugins a,b,c, --multisite, --template-id. List location ids (they are regions, e.g. Asia Pacific, United States, Europe):

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" call app.controllers.sites_controller.sites_locations_get
```

## Clone a site

Clone is safe (non-destructive) and does not require --yes. It returns an async task; use --wait to poll until the clone finishes. The source site is LOCKED during a clone, so other operations on it return a 400 "site is currently locked" until it completes.

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" site clone <site_id> --label "my-site-copy" --wait
```

## Update site metadata

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" call app.controllers.sites_controller.sites_id_patch --param id=<site_id> --data '{"name":"new-name"}'
```

## Lock and unlock a site

Locking prevents changes, and that includes new orders and new posts. Useful before a deploy or handover. Both commands need `--yes`, so confirm with the user first.

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" call app.controllers.sites_controller.sites_id_lock_post --param id=<site_id> --yes
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" call app.controllers.sites_controller.sites_id_lock_delete --param id=<site_id> --yes
```

## Transfer a site

Transfer requires --yes. Present a scope review first: confirm target email, what access moves, and that the sender loses ownership.

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" call app.controllers.customer_site_transfers_controller.customer_site_transfers_post --param id=<site_id> --data '{"email":"recipient@example.com"}' --yes
```

## Delete a site

Destructive. Requires --yes. Confirm the site name and ID. Recommend a backup first.

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" site delete <site_id> --yes
```

## View site tasks

All async operations produce tasks. Poll status here:

```
"${CLAUDE_PLUGIN_ROOT}/bin/rocket" call app.controllers.sites_controller.sites_id_tasks_get --param id=<site_id>
```

## Safety summary

Operations requiring --yes: delete, transfer. Clone and create do NOT require --yes.
