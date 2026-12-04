# B287 — `install_plugin` response omits `frontend.trusted` / `frontend.needs_consent`, 500s any plugin shipping widgets (target: next patch)

> **Number needs confirming.** B286 is the highest I could see from outside core;
> B287 is a guess. Per `docs/10-filing-core-tickets.md`, a duplicate is worse
> than a gap — please reassign on intake if it collides.

**Severity:** High — every plugin that declares `frontend.components` gets a 500 from install, and the response that drives the frontend-trust consent UI never reaches the browser.
**Type:** Plugin installer / response model
**Filed by:** google-search-console v0.1.0
**Filed on:** 2026-08-30

## Repro

1. Take the `nousviz-plugin-authoring` skeleton unchanged — it declares
   `frontend.components` out of the box — or any plugin with:

   ```yaml
   frontend:
     components:
       - name: SomeWidget
         path: widget/dist/SomeWidget.js
   ```

2. Install it on a current core via `POST /api/plugins/{plugin_id}/install`.

**Expected:** 200, with a response body whose `plugin.frontend` carries the
declared components plus the trust state, so the install UI can render the
"This plugin includes custom frontend code — Trust this plugin?" consent
banner.

**Actual:** HTTP 500. Observed on a live instance 2026-08-30:

```
500 on POST /api/plugins/google-search-console/install
fastapi.exceptions.ResponseValidationError: 2 validation errors:
  {'type': 'missing', 'loc': ('response','plugin','frontend','trusted'),
   'msg': 'Field required',
   'input': {'components': [{'name': 'GscExplorer',   'path': 'widget/dist/GscExplorer.js'},
                            {'name': 'GscProperties', 'path': 'widget/dist/GscProperties.js'}]}}
  {'type': 'missing', 'loc': ('response','plugin','frontend','needs_consent'),
   'msg': 'Field required', 'input': {...same...}}
  File "/opt/nousviz/apps/api/src/routes/plugins.py", line 1496, in install_plugin
```

The `input` is the plugin's **raw manifest** `frontend:` block, passed through
untouched — which is the tell.

Note the install itself **succeeds**: files land, migrations run, the router
registers (`plugin loader — registered router (prefix=/api)` two seconds
earlier), and credentials save and lifecycle hooks run normally afterwards.
Only the HTTP response fails to serialise. So the damage is (a) an alarming
500 toast on a successful install, and (b) the consent payload never arriving.

## Root cause

Read/write asymmetry — the G-8 pattern. Core enriches the `frontend` object
with trust state in **every read path** but not in the install path.
Citations from v0.9.5.1 (`apps/api/src/routes/plugins.py`); the response model
that makes this fatal was added after that version, so line numbers will have
moved:

```python
# ~line 552 — plugins LIST endpoint
declared_fe = _frontend_components_from_manifest(data)
if declared_fe:
    trusted = _is_frontend_trusted(plugin_id)
    entry["frontend"] = {
        "components": declared_fe,
        "trusted": trusted,
        "needs_consent": not trusted,
    }

# ~line 763 — plugin DETAIL endpoint
data["frontend"] = {
    "components": declared,
    "trusted": _is_frontend_trusted(plugin_id),
    "needs_consent": not _is_frontend_trusted(plugin_id),
}

# ~line 3003 — frontend-components endpoint
return {"plugin_id": ..., "components": components,
        "trusted": trusted, "needs_consent": bool(components) and not trusted}
```

`install_plugin` does none of this. It returns the manifest's `frontend` dict
verbatim. That was harmless while the response was untyped; once a response
model started requiring `trusted` / `needs_consent`, the same code path became
a guaranteed 500 for exactly the plugins the consent flow exists to serve.

## Why a plugin can't fix this

The two missing fields are **core-owned trust state**, read from
`plugin_settings._trust_frontend` via `_is_frontend_trusted()`. A plugin has no
business asserting whether an operator has trusted it — that's the whole point
of the consent mechanism. `docs/02-plugin-contract.md` explicitly lists trust
state under "What core sets that you should NOT set."

A plugin *can* smuggle the keys through by declaring them in its manifest
(see Workaround), because the validator ignores unknown keys under `frontend:`
and install echoes the dict back. That is precisely the kind of workaround that
calcifies a core bug into a de-facto contract, and it would have every plugin
author hard-coding a trust value they must not control. Hence this ticket
rather than a plugin-side patch.

## Suggested fix

Enrich in `install_plugin` exactly as the read paths already do, immediately
before the return at `plugins.py:1496`:

```python
# apps/api/src/routes/plugins.py, in install_plugin() before returning
# After:
declared = _frontend_components_from_manifest(manifest)
if declared:
    trusted = _is_frontend_trusted(plugin_id)
    manifest["frontend"] = {
        "components": declared,
        "trusted": trusted,                 # always False on a fresh install
        "needs_consent": not trusted,
    }
```

Better still, since this is now the fourth site building the same object:
extract a `_frontend_block(plugin_id, manifest) -> dict | None` helper and call
it from all four. The bug is a direct consequence of the shape being rebuilt by
hand in each place — a fifth caller will get it wrong the same way.

## Test plan

- [ ] Installing the authoring skeleton (which declares `frontend.components`)
      returns 200, not 500
- [ ] The 200 response's `plugin.frontend` has `components`, `trusted: false`,
      `needs_consent: true` on a fresh install
- [ ] The install-consent banner renders from that response without a second
      fetch (the stated reason for the enrichment at line ~763)
- [ ] After clicking Trust, `trusted: true` / `needs_consent: false` on the
      detail endpoint — unchanged behaviour
- [ ] Regression: a plugin with **no** `frontend:` block still installs, and its
      response has no `frontend` key
- [ ] Contract test asserting all four sites emit the same shape, so the next
      response-model tightening can't reintroduce this
- [ ] google-search-console v0.1.0 installs cleanly and shows the trust banner

## Workaround (interim)

Plugin-side, viable but **not recommended as a permanent contract**: declare the
core-owned fields in the manifest so the echoed dict satisfies the response
model.

```yaml
frontend:
  trusted: false          # B287 workaround — core-owned, remove when fixed
  needs_consent: true     # B287 workaround
  components:
    - name: GscExplorer
      path: widget/dist/GscExplorer.js
```

Verified safe against v0.9.5.1: `validate_frontend_components_block` inspects
only `components` and ignores sibling keys, and all three read paths *rebuild*
the `frontend` object wholesale, so the manifest values are overwritten with the
real trust state everywhere except the install echo. It unblocks install without
affecting trust.

It is still the wrong shape — plugins asserting their own trust state — so it
should be removed the moment core ships the fix.

**Operator-side alternative, no plugin change:** ignore the 500. The install
completes; the plugin works. Trust can be granted from the Plugins list
(`POST /api/plugins/{id}/trust-frontend`) rather than the install banner.
