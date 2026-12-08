# Checking the effective tool set before the first prompt (k2, re-run in k16)

Question from `docs/architecture.md` §3 and §7.1 (verksted-core invariant 7): after
`session.create` and before `prompt.submit`, can a client that uses only public interfaces
learn the session's **effective** tool set reliably enough to refuse a start that exceeds
the request or the ceiling?

First answered by k2 against Hermes `ad2b705` (= v0.22.6-414). **Re-run by k16 against the pin,
Hermes v0.23.6 = `a6d60eda`**, where an explicit `toolsets` list became strict (Hermes commit
`410176be97`, 2026-11-14; `docs/hermes-interfaces.md` §0 W3). Every line number below is
`a6d60eda`'s unless it names another revision. Every claim is marked:

- **[read]**: taken from the source at the cited lines.
- **[exercised]**: run in an in-process harness on Linux: the real
  `gateway.session_controls.AuthorityConnection` dispatch against a throwaway `HERMES_HOME`
  (Evidence, at the end).

Nothing here ran in the Desktop GUI or on a separately started gateway, and nothing has been
exercised on Windows.

## Verdict

**Yes, at toolset level, using public interfaces only.** No Hermes extension is needed for v1.
An exact allowlist of tool names cannot be checked, which matches the v1 boundary in §3.

- **Where to read it.** `info.enabled_toolsets` in the `session.create` reply (the same object
  `session.info` and `session.resume` return) is the toolset list the first turn passes to the
  agent build, after every fold-in and after `agent.disabled_toolsets`. [read + exercised]
- **What the effective set allows.** Only tools from that set can be called (§4). [read]
- **What a list means at v0.23.6.** An explicit list is exact for plugin toolsets and MCP
  servers: every one it does not name is dropped, and a named one is granted. Two built-in
  fold-ins remain (§2): `context_engine` under a non-default context engine, and `x_search`
  with xAI credentials when the list names no configurable or plugin toolset. `[]` is empty
  unless xAI credentials are present.
- **What the default means.** Without a list the session gets the profile's defaults plus every
  enabled plugin toolset (Verksted's own and `claude_code_sessions` included), every enabled MCP
  server and, on `gui`, the Desktop surface toolsets. Every refresh re-derives it (§3).
- **The check stays.** It is no longer the main defence against plugin and MCP fold-ins (Hermes
  drops them now), but it still catches real cases: the two built-in fold-ins, the default case
  (D1, k15), a fail-open inventory, and any later Hermes change to the rules.

## 1 Where the effective set can be read

| Interface | Field and shape | Source | Effective or requested |
|---|---|---|---|
| `session.create` reply | `result.info`: `enabled_toolsets: list[str]`, `tools: {toolset: [names]}`, `tool_count`, `lazy`, `mcp_servers`, `desktop_protocol`, `launch_request` | create ends in a resume; `info` from `snapshot_info` (`gateway/session_controls.py:769`) | `enabled_toolsets` is **effective**. `launch_request.toolsets` echoes the request. [read + exercised] |
| `session.info {session_id}` | the same object | `session_controls.py:615-620` → `gateway/session_local_inventory.py:134-206` | effective; equal to the create reply's `info` in every probe case that created a session (25) [exercised] |
| `session.resume` reply | `result.info`, computed **after** any policy refresh | refresh `session_controls.py:742-743`, `info` `:769` | effective at that moment [read + exercised] |
| `tools.show {session_id}` | `{sections: [{name, tools: [{name, description}]}], total}` | `gateway/session_ancillary.py:64-105` | the effective tool **names**, recomputed apart from the inventory; errors propagate [read + exercised] |

- **`info.mcp_servers` lists the profile's configured servers**, the disabled ones included,
  whatever the session selected (with `[file]` it still listed `fakemcp` and `offmcp`). It is
  not the session's selection; `enabled_toolsets` is. [exercised]
- **Lazy session** (no agent yet): `enabled = policy.current_toolsets(config)`; the first turn
  uses the same call (`policy_turn_toolsets`, `gateway/session_policy.py:1193-1199`;
  `current_toolsets` `:270-278`). **Built agent:** `enabled = agent.enabled_toolsets`
  (`session_local_inventory.py:152`). [read]
- **Fail-open:** if the lazy builder raises, the inventory reports `enabled_toolsets: []`
  and `tools: {}` with only a log line (`session_local_inventory.py:154-162`). An empty list on its
  own is not proof; `tools.show` is the independent count. [read]
- **`info.tools` and `tool_count` mislead**: deferred plugin and MCP tools sit behind
  `other: [tool_search, tool_describe, tool_call]`, and grouping uses each tool's registered
  toolset. Use `enabled_toolsets` for the check and `tools.show` for display. [exercised at
  `ad2b705`; not re-run]

## 2 What `toolsets` means at v0.23.6

Validation and resolution: `_resolve_toolsets` (`gateway/session_policy.py:670-731`).

- Each name must satisfy `saved_toolset_resolver` (`hermes_cli/toolset_validation.py:81`):
  registered toolsets, configured MCP servers (bare or `mcp-<name>`), plugin toolset keys,
  `hermes-<platform>` bundles, `no_mcp`. Naming a disabled MCP server is refused
  (`session_policy.py:691-694`); `desktop_ui` is refused off `gui` (`:695-696`). [read + exercised]
- The list becomes `platform_toolsets.cli` and is resolved by `tools/toolsets.py::_get_platform_tools`
  (`:928-1006`). [read]
- **New at v0.23.6:** `_unnamed_extension_toolsets` (`session_policy.py:734-748`) removes every
  plugin toolset key and every enabled MCP server the list does not name, unless the list holds
  `all` or `*` (`:738-739`); applied at `:706-707`. [read + exercised]
- The post-check is still "requested tools ⊆ effective tools" (`:714-716`), never an exact one.
  [read]
- An explicit **empty** list is "none": no MCP merge (`tools/toolsets.py:986-989`) and no
  `context_engine` (`:981`). `[no_mcp]` is *not* an empty list to Hermes. [read + exercised]

Probe profile (Evidence): plugins `verksted` (the real package), `probe` (toolset `probe`) and a
stand-in for hermes-claude-code-sessions (toolset `claude_code_sessions`); MCP server `fakemcp`
(enabled, never connects) and `offmcp` (`enabled: false`). Every case ran with `source: "gui"`
(what the Desktop SDK sends) and `source: "tool"`; the explicit lists gave the same result on
both. "+extras" is the same profile with `context: {engine: k16engine}` and `XAI_API_KEY` set.
[exercised]

| `toolsets` sent | Effective (profile as installed) | `tools.show` total | Effective (+extras) |
|---|---|---|---|
| *(absent)*, `gui` | the profile default + `claude_code_sessions`, `fakemcp`, `probe`, `verksted` + `catalog`, `desktop_ui`, `project` (24) | 35 | 26 toolsets |
| *(absent)*, `tool` | the same without `catalog`, `desktop_ui`, `project` (21) | 23 | — |
| `[file, web]` | `[file, web]` | 6 | `[context_engine, file, web]` |
| `[file]` | `[file]` | 4 | `[context_engine, file]` |
| `[]` | **`[]`** | **0** | `[x_search]`, total 1 |
| `[no_mcp]` | `[]` | 0 | `[context_engine, x_search]`, total 1 |
| `[file, no_mcp]` | `[file]` | 4 | `[context_engine, file]` |
| `[file, probe]` | `[file, probe]` | 5 | + `context_engine` |
| `[file, verksted]` | `[file, verksted]` | 5 | + `context_engine` |
| `[file, claude_code_sessions]` | `[claude_code_sessions, file]` | 5 | + `context_engine` |
| `[file, fakemcp]` / `[file, mcp-fakemcp]` | `[fakemcp, file]` (both spellings report `fakemcp`) | 4 | + `context_engine` |
| `[file, offmcp]` | error 4001 `invalid_params`, `detail: "MCP server 'offmcp' is disabled in config"` | — | same |
| `[file, nosuchset]` | error 4001, `detail: "unknown or invalid toolset name: 'nosuchset'"` | — | same |
| `[hermes-cli]` | error 4001, `detail: "not available on this surface: kanban_…"` | — | same |
| `[all]` | `all` itself plus every toolset, plugins and `fakemcp` included | 35 | same |
| `[file, desktop_ui]` | `gui`: `[desktop_ui, file]`; `tool`: error 4001 `desktop_ui is only available on the Desktop` | 14 | + `context_engine` |

What follows from the table:

- **An explicit list is exact for plugin toolsets and MCP servers.** A plugin toolset or server
  is in the session exactly when the list names it. Naming grants it: `[file, verksted]` gives
  the child Verksted's own tool, which is why a folder list may never name `verksted`
  (`verksted/config.py`, C19). [exercised]
- **Two built-in fold-ins remain** (both [read + exercised]):
  - **`context_engine`**, when `context.engine` is not `compressor` and the list is not an
    explicit empty one (`tools/toolsets.py:979-982`, `_context_engine_active` `:900`). It joins
    every non-empty list, `[no_mcp]` included.
  - **`x_search`**, when xAI credentials exist and the list names no configurable or plugin
    toolset, so Hermes takes its composite branch (`_composite_toolsets`, `:873-883`;
    the branch choice `:970-973`). That hits `[]` and `[no_mcp]`.
  - Still possible, not seen on `cli`: recovered platform-native toolsets (`:975`, `:1026-1046`) and
    recently shipped toolsets (`_RECENTLY_SHIPPED_TOOLSETS`, `:786`, empty at this pin). [read]
  - `agent.disabled_toolsets` is subtracted last (`:996-1002`). [read]
- **`[]` is empty** on a profile without xAI credentials, whatever plugins and MCP servers it
  enables. With xAI credentials it is `[x_search]`, and the check refuses it. Verksted therefore
  sends `[]` as `[]`: `[no_mcp]` would add `context_engine` (k16 change in `config.start_toolsets`).
  [exercised]
- **`no_mcp` no longer keeps a list from growing** (§3: lists without it do not grow either). It
  still keeps a non-empty list from granting a *named* MCP server: `[file, fakemcp, no_mcp]`
  drops `fakemcp` (`_merge_mcp_servers`, `:1062-1063`), so the check sees it missing and refuses.
  That is decision M3 (§8). [read; the plain `no_mcp` cases exercised]
- **Unknown names are refused** as `invalid_params` with `field: "toolsets"`. Hermes never drops
  them silently. [exercised]
- **Default (no `toolsets`).** `platform_toolsets.cli` (or the platform default) plus every
  enabled plugin toolset not declined in `known_plugin_toolsets.cli`
  (`_enabled_plugin_toolsets`, `:886-897`), every enabled MCP server and, on `gui`, the client
  surface toolsets `catalog`, `desktop_ui`, `project` (`session_policy.py:717-726`). A coding
  workspace may replace the default with `focus_toolsets` (`:699-702`). Declining a plugin
  toolset through `known_plugin_toolsets.cli` removes it from the default
  (`claude_code_sessions` gone, exercised), but for every session of that profile, the parent's
  included.

## 3 Can the set change after create?

`LocalSessionPolicy.current_toolsets` (`session_policy.py:270-278`) returns the frozen set for
every session created **with** a `toolsets` list; only a following session without one is
re-resolved per turn. [read]

| Path | Explicit list (with or without `no_mcp`) | Default (no list) | Source |
|---|---|---|---|
| `session.resume` from a connection that does not hold the session (refresh) | **unchanged** [exercised] | **re-derived** from the live profile; grew by a newly enabled plugin and MCP server [exercised] | `gateway/session_policy_refresh.py:52-78` (`_settings`, re-derive only without a list `:63-66`), `:91-128` (`_mcp_servers`: the strict pick re-resolved, `:114`), `:244-263` |
| `reload.mcp` | unchanged [exercised] | MCP part can grow [read] | `gateway/session_ancillary.py:321-373` |
| `follow_profile_config` / adopted Bot Chat | still frozen with an explicit list | re-resolved every turn | `session_policy.py:270-278` |
| `onboarding` added per turn | only for an onboarding chat | same | `session_policy.py:1193-1199` |
| Desktop client's implicit `session.resume` before `prompt.submit` when the session is not attached on that socket | triggers the refresh above; cannot grow | **can grow, unseen by the plugin** | `apps/desktop/src/api/client.ts:53-64`, `:553-570` |

Drift probe [exercised]: five sessions were created, then the profile's config gained an enabled
plugin `lateplug`, an MCP server `latemcp` and `platform_toolsets.cli: [file, web, terminal]`,
and plugin discovery ran again. A `session.resume` from a fresh connection, then `reload.mcp`,
then `session.info` gave:

- default → `[catalog, claude_code_sessions, desktop_ui, fakemcp, file, latemcp, lateplug, probe,
  project, terminal, verksted, web]` (was the 24-toolset default);
- `[file, web]` and `[file, web, no_mcp]` → `[file, web]`, unchanged;
- `[file, fakemcp]` → `[fakemcp, file]`, unchanged;
- `[]` → `[]`, unchanged.

`session.info` *before* the resume still showed the old sets. A committed refresh evicts the
cached agent; `revision` does not move on a refresh, and there is no "submit only if the
policy is unchanged" (k2 at `ad2b705`, not re-run). Tool names inside a toolset can still move
between turns (MCP tools on connect, `check_fn`), below the v1 boundary.

## 4 Is visible the same as executable?

Yes, at tool level. [read at `a6d60eda`, spot checks]

| Path | How it is gated | Source |
|---|---|---|
| Agent loop | refuses any tool name not in `agent.valid_tool_names` | `agent/turn_tool_round.py:104-130`, `agent/turn_tool_validation.py:109` |
| Where `valid_tool_names` comes from | the tools built from the session's toolsets | `agent/agent_init.py:1002` |
| Tool Search bridge (`tool_call`) | scoped to the session's own deferrable names | `agent/turn_tool_validation.py:64`, `agent/tool_executor.py:371` |
| `execute_code` sandbox | gets `enabled_tools=valid_tool_names` | `agent/tool_executor.py:1763` |
| Delegated children | never gain tools the parent lacks | `agent/subagents/toolsets.py:80-110` |

`tools.show` builds its list with the same `get_tool_definitions` the agent build uses
(`session_ancillary.py:79-104`), so `enabled_toolsets` names exactly the toolsets whose tools
are offered and executable.

## 5 Can the agent-plugin side compute the same set?

Only through private helpers (`gateway.session_policy._resolve_toolsets`,
`tools.toolsets._get_platform_tools`) fed with the target profile's config, and the
plugin-toolset registry they read is the parent process's, not necessarily the child
profile's. Such a computation is advisory at best; the authoritative check is on the create
reply. Unchanged since `ad2b705`. [read]

## 6 The check algorithm

As implemented (`verksted/config.py`, `verksted/desktop/plugin.js`), with the k3 audit and k8
corrections folded in.

**Agent plugin, at `verksted run`**

1. Resolve `L` (the nearest list) and the ceilings from `.verksted.yaml` and the plugin setting
   `toolset_ceiling`; a list beyond a ceiling is refused, never clipped. Refuse a name that is
   not a string, a duplicate, `all`, `*`, `hermes-*`, `no_mcp` or `verksted`. Names Hermes does
   not know are left to Hermes (`invalid_params` → run `refused` with Hermes' `detail`).
2. Store the request `T` and the expectation `E = sorted(L)`:
   - `T = L + ["no_mcp"]` for a non-empty `L` (M3), `T = []` for `L = []` (§2);
   - no `toolsets` at all when there is no list and no ceiling (default case, D1); under a
     ceiling a list is required.

**Desktop part, per start** (one retained route, `host.retainProfile`)

1. `session.create` with `T`, never a `title` (Hermes resolves a title before `request_id`),
   never `follow_profile_config`. An error with `field: "toolsets"` ends the run `refused`.
2. Check the reply's `info` (`checkInfo`). Refuse unless:
   - `desktop_protocol == "hermes-gateway-v1"`, `lazy === true`, `enabled_toolsets` a list of
     strings;
   - with a list: `E ⊆ effective ⊆ E ∪ {verksted}` (Verksted's own toolset tolerated, M2;
     at v0.23.6 Hermes no longer adds it to a list, so the tolerance only matters if that changes);
   - without a list: no `claude_code_sessions` in the effective set (k15, `NAMED_ONLY_TOOLSETS`; §8 D4), and
     the set is recorded as the baseline;
   - in a profile other than the parent's: no `verksted` at all (k5).
3. `tools.show` must succeed with a numeric `total`. If the effective set names nothing beyond
   Verksted's own toolset, `tools.show` may list only Verksted's own tool and its `total` must
   equal what it lists: the guard against the fail-open inventory (§1).
4. Immediately before `prompt.submit`, `session.info` again and the same check; in the default
   case a set that grew past the baseline is refused. After a reconnect (connection epoch moved)
   the part re-attaches with its own `session.resume` and checks that `info` instead.
5. A follow-up turn (`verksted send`) first resumes, then checks with `lazy` relaxed.
6. Reconciling a run left in `submit_requested` (k8 P1): adopt our own pending admission if the
   snapshot shows one; otherwise check again with `lazy` relaxed and repeat the **identical**
   submit (same `submission_id` and text, which Hermes replays or admits once). A lazy session
   that fails the check is refused; a non-lazy one that fails it ends
   `unknown/submit_unconfirmed`.

**If a check fails** the run becomes `refused` with the reason and both lists, no prompt is
submitted, and the tool reply names the fix (a slim profile, or the toolset in
`.verksted.yaml`).

**Why the check holds.** With a list, §3 shows no refresh path adds a toolset, so the two reads
bracket the only window left. In the default case the set can grow on any refresh; the baseline
comparison catches it at every check, but not between the last check and the submit.

## 7 "Not checkable" and "exceeded"

`toolsets_not_checkable` when: the reply has no `info` or no list of strings in
`enabled_toolsets`; `desktop_protocol` is not `hermes-gateway-v1` (a legacy remote, k1 §1a);
`lazy` is not `true` at the first check; `tools.show` fails, has no `total`, or lists tools for
an effective set that names nothing beyond Verksted's own; requested names are missing from the
effective set (for example `mcp-<server>`, which Hermes reports as `<server>`); in the default
case the set reads empty after a non-empty first read.

`toolsets_exceeded` when: effective − `E` − {verksted} ≠ ∅ (at v0.23.6: `context_engine`,
`x_search`); `verksted` appears in a run for another profile; in the default case the set grew
past the baseline, or holds `claude_code_sessions` (k15).

## 8 Decisions D1, M2, M3 and D4 at v0.23.6

Taken as working choices on 2026-11-03 (§10); re-assessed here against the measurements. They
remain proposals for the maintainer.

- **D1, the default case: stays (a).** The default is still the only case Hermes re-derives on
  every refresh, so under a ceiling the list must be explicit; without a ceiling no `toolsets`
  are sent, the effective set is recorded and shown, and a later check refuses growth.
  The alternative (b), proposing `T` from the profile's defaults through a private helper, is
  no more attractive at v0.23.6.
- **M2, plugin toolsets riding into a list: settled by Hermes.** A list gets a plugin toolset
  only by naming it. The "save the Tools config once" advice is obsolete for lists. Verksted's own
  toolset is still tolerated in the comparison (harmless now; dropping the tolerance is a
  possible tightening). In the default case plugin toolsets still ride in, Verksted's own
  included, so the tool-side recursion guard (depth 1) and the `verksted`-in-another-profile
  refusal stay.
- **M3, MCP servers in a list: kept as "a list grants no MCP server".** Without `no_mcp` a list
  would now grant exactly the servers it names, and none could join later (§3), so lifting M3
  would be safe; it is a design change for the maintainer (architecture §3 speaks of "native"
  toolsets). Until then a non-empty list carries `no_mcp`, and `[]` goes as `[]`.
- **D4, Claude Code sessions (k15): a child gets `claude_code_sessions` only from a list that
  names it.** With a list this already holds through Hermes. Without one the profile's defaults
  carry it, and v0.23.6 offers no create-time exclusion (`CREATE_FIELDS`,
  `session_policy.py:15-20`; the Desktop client's create allowlist,
  `apps/desktop/src/api/canonical-protocol.ts:542`). The Desktop check refuses such a start
  instead (§6 step 2). Declining the toolset in the profile's Tools config also works, but for the
  parent too.

## 9 Optional Hermes extensions

- **Exact lists.** Landed upstream for plugins and MCP (`410176be97`). What remains for a fully
  exact list is the `context_engine` and `x_search` fold-ins (and future recently shipped or
  recovered toolsets); a small upstream change could skip them for an explicit list. Not needed
  for v1: the check refuses them.
- **Per-session exclusion.** A `session.create` field that removes named toolsets from the
  default would let Verksted keep the default case and drop `claude_code_sessions` instead of
  refusing; it would also need to pass the Desktop client's create allowlist.
- **Exact tool names.** Still the separate extension named in architecture §3: a session-policy
  allowlist applied to visibility and execution alike.

## 10 Decisions taken for v1 (pending maintainer review)

Taken on 2026-11-03 by the orchestrating agent during the unattended overnight run, so that
k3–k9 could proceed; re-assessed for v0.23.6 in §8. They are working choices, not the
maintainer's decisions.

- **D1 → option (a).** Under a ceiling an explicit list is required (the nearest explicit list
  is the selection, every ancestor list a ceiling). Without any list and without a ceiling, no
  `toolsets` are sent, the effective set is recorded at start and shown, and a later check
  refuses growth.
- **M2 → Verksted's own toolset is tolerated, everything else is checked.** In exchange the tool
  refuses every start from a session that is itself a Verksted child (recursion guard, v1:
  depth 1). At `ad2b705` other plugin toolsets rode into every list and were refused as
  "exceeded"; at v0.23.6 Hermes drops them (§2).
- **M3 → `no_mcp` in non-empty lists.** A list grants no MCP servers in v1; MCP access goes
  through the default case or a slim profile. (Until k16 `[]` was sent as `[no_mcp]` too.)
- **C2 gate accepted.** v1 starts only on a canonical route whose `runtime.describe` lists
  `durable-admission-v1`; only `-32601` means a legacy route and refuses, any other error leaves
  the run claimable for a later attempt.
- **C1 accepted.** Children are identified by the stored session id; `source` is not relied on
  (the SDK sends `gui`).

## 11 Corrections after the k3 audit (superseded)

Folded into §6 and §7. The one point that changed afterwards: the k3 rule "reconcile at
`submit_requested` ends `unknown/submit_unconfirmed` without a submit" is **superseded by k8
P1** — the part checks again with `lazy` relaxed and repeats the identical submit (§6 step 6).

## 12 Open points for the Windows run

Nothing below has been exercised on Windows or in the GUI.

1. `host.requestProfile(route, 'session.create' | 'session.info' | 'tools.show' |
   'session.resume', …)` reaches the canonical owner and returns `info.enabled_toolsets`,
   `lazy: true` and `desktop_protocol: "hermes-gateway-v1"`.
2. The maintainer's real profile: which toolsets the default case brings (plugin toolsets,
   MCP servers, `claude_code_sessions` once hermes-claude-code-sessions registers its tools);
   whether `context.engine` or xAI credentials add `context_engine` / `x_search` to lists.
3. Windows-only availability inside toolsets (`terminal`, `computer_use`): it changes tool
   names, not `enabled_toolsets`.
4. A reconnect between create and submit: the explicit resume leaves the client attached, so it
   sends no second implicit resume.
5. The user opens the child via "Session öffnen" before the submit: the set stays as checked.

## Evidence

- **Harness (k16):** `AuthorityConnection(initialize_session_authority(runner, …), …)` with a
  `SessionStore` runner, as in Hermes' own `tests/gateway/test_canonical_session_inventory.py`;
  plugins loaded by importing `model_tools` in the throwaway home. One process per home, because
  plugin discovery is process-wide. Hermes `a6d60eda`, `.dev/venv`, Linux.
- **Homes:** under `.dev/k16/` (gitignored), deleted after the run: `plain` (the table),
  `extras` (+`context.engine`, `XAI_API_KEY`), `drift` (§3), `declined`
  (`known_plugin_toolsets: {cli: [claude_code_sessions]}`). Plugins enabled through
  `plugins.enabled` in `config.yaml`, never `hermes plugins enable`; no `gateway ensure`.
- **Stand-ins:** `probe`, `lateplug` and `claude_code_sessions` are one-tool plugins registering
  into a toolset of their name. hermes-claude-code-sessions itself registers no tool yet (its
  HEAD `5205b75`); the toolset name `claude_code_sessions` is assumed from its plugin name.
- **Scripts:** in `.dev/k16/scripts/`, not committed; the e2e suite (`tests/e2e`) is where the
  claims belong.
- **Known harness artefact:** the create-internal resume logs "keeps its stored policy on
  resume: AttributeError" (stub runner); the later resume from a fresh connection refreshed
  normally (the default case moved).
- **k2 at `ad2b705`:** harness and homes `.dev/home-k2/*`; there every enabled plugin toolset
  joined every list unless declined in `known_plugin_toolsets.cli`, every enabled MCP server
  joined unless `no_mcp` was sent, and `[]` was not empty. Those results are history now.
