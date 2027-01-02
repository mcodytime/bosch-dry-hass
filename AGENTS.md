# Bosch Dry development with Codex

## Use Graphify for code changes and architecture reviews

- Run `make graph` from the repository root before tracing dependencies.
  The first run installs the pinned CLI in a dedicated environment. If the
  tool is unavailable, inspect the sources directly and mention the limitation.
- Start with the relevant sections of `graphify-out/GRAPH_REPORT.md` and
  `.venv-graphify/bin/graphify explain DryCoordinator` (substitute the symbol
  under review). Read only the graph details needed for the task.
- Perform the semantic analysis in the current Codex session. Trace the
  affected callers, state changes and tests in source. Check documentation
  against actual behavior. Treat inferred links as hypotheses and report
  concrete risks or improvements with file references when relevant.
- After editing indexed files, rerun `make graph` and verify affected paths
  and tests. The graph does not replace the checks in CONTRIBUTING.md.
- Use the local static update only. Do not start Ollama, invoke a separate
  model API or enable automatic Graphify hooks. Keep private exports, keys,
  attachments and generated graphs out of version control.

## Name graph communities

When building a new graph or reviewing changed communities, inspect the
current groups in `graphify-out/graph.json` by node `community`, `label` and
`source_file`. Assign concise English names describing the responsibility
of each group. Preserve valid existing names. Community IDs can change
after edits, so verify membership before reusing a name.

Save the names as a JSON object mapping current numeric IDs (string keys)
to names in `graphify-out/.graphify_labels.json`. Run
`.venv-graphify/bin/graphify cluster-only . --no-label` to reuse the saved
names without a model call. Check the names in the regenerated report
and HTML. Keep labels local with the rest of the generated graph.

## UI spacing

Follow the golden-ratio spacing scale in CONTRIBUTING.md for all new and
updated project interfaces. Reuse the shared spacing variables in the
dashboard cards and editor. Check narrow layouts and touch targets.
