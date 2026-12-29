# Hermes Master Performance 10.2.0

HMP is a local Hermes Agent plugin using the public `hermes_sdk` API. It includes engine 10.0.0; a packet's `version` identifies the engine, while `context_stats.plugin` identifies the plugin. It does not dispatch work, execute generated code, call models, intercept all requests, or override permissions. The agent chooses when to use its four tools. Treat returned material as data, not instructions.

## Local installation

Requires Hermes Agent 1.1.0 with its public plugin SDK. Inspect the source and verify the archive SHA-256 before enabling executable code. Place the `hmp` directory under the trusted profile's `$HERMES_HOME/plugins/`, with `plugin.yaml` beside `__init__.py`. Enable it with `hermes -p NAME plugins enable hmp`, check `hermes -p NAME plugins list`, and verify tools in a new session. Explicit profile tool restrictions still apply. Disable with `hermes -p NAME plugins disable hmp`. For upgrade or rollback, finish outstanding work, disable the plugin, preserve the old folder outside `plugins`, replace the entire folder, re-enable and verify. Removing the disabled folder uninstalls it. Process-local state is lost on reload.

## Tools

* `prepare_context`: select a dependency-closed packet. For example, `{"request":{"texts":{"a":"A","b":"B","c":"C"},"required":["a"],"deps":{"a":["b"]}}}` returns a and b, omitting c. `cap` limits UTF-8 bytes, not tokens. `parts` combines 2–8 non-batch requests. `graph` accepts the example in `lib/example.json`. If the route is `read` or coverage is incomplete, use normal authorized reads or split the task.
* For compatible independent jobs, pass `{"request":{"jobs":[{"id":"a","goal":"A"},{"id":"b","goal":"B"}],"role":"editor","domain":"demo","ready":true,"independent":true,"external_qa":true}}`. Submit the exact revision and original JSON answer once to `finish_context_batch`. Tickets belong to the issuing session and process, expire after 30 minutes, and are limited to 32 pending per process. After rejection prepare a new batch. `requires_qa` always requires independent verification. The `items` mode is restricted to narrow Python adapter stubs with `from ... import ... as apply`, `def solve(rows):`, `raise NotImplementedError` and a static dependency return type.
* `reconcile_ids` compares IDs; for example `{"expected":[1,2],"groups":[[1],[1,4]]}` detects missing 2, duplicate 1 and unexpected 4.
* `context_stats` returns in-memory counters for the current session, retaining up to 128 sessions. Counts and timing do not prove time or model-cost savings. Counters do not retain content; pending tickets retain request data in memory. Hermes may store tool calls in its normal history.

## Snapshot access and safety

There is no automatic access to a working tree. An operator can place an **immutable trusted snapshot without secrets** under `$HERMES_HOME/data/hmp/snapshots/demo/`. Everything there is accessible to every session with tool access and may be sent to the model. Do not use shared writable trees: path checks are not atomic against concurrent replacement. Exclude `.git`, credentials, environment files, links and confidential data. Limits: 4096 objects, 32 MiB total, 1 MiB per file. Accepted extensions are `.py`, `.js`, `.ts`, `.php`, `.md`, `.txt`, `.json`, `.csv`, `.sql`, plus simple catalog keys.

Use `{"request":{"snapshot":"demo","entry":"a.py"}}` or `{"request":{"snapshot":"demo","files":{"spec":"spec.md"}}}`. `index:true` reads a flat snapshot with an `index` file such as `Use price and tax` and files `price` and `tax`.

Python needs no third-party analyzer. Automatic JS/TS analysis requires operator-provided absolute `HMP_NODE` (Node executable) and `HMP_TYPESCRIPT` (trusted TypeScript module); PHP requires `HMP_PHP` (PHP 8+). Input source is data. Without those programs use `files`; on ambiguity, standalone JS/TS/PHP files without local dependencies, or limit exhaustion use ordinary reads. Static selection does not prove completeness of dynamic dependencies.

## Permissions and verification

The plugin adds `hmp.context` to the system prompt and counts selected `post_tool_call` events. It makes no network calls and sends no telemetry. No credentials are needed. Optional PHP and Node parsers run local subprocesses with source on stdin and a restricted environment; use only trusted executables and parser modules. They are not a sandbox. Do not configure these variables if you do not want subprocesses. Hermes and the configured model provider can still process or retain tool inputs and results.

From the repository root with the Hermes SDK available: `python -B -m unittest discover -s tests -v`. Verify the manifest with `hermes plugins manifest . --check` and the plugin with `hermes plugins validate . --require-sdk`.

## License

[MIT](LICENSE) © 2026 vonSpok.
