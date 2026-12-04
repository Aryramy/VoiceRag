---
trigger: always_on
description: "Query the local Graphify knowledge graph via MCP before grepping or reading multiple files."
---

## graphify

When `graphify-out/graph.json` exists:
- **Prefer MCP tools first**: For architecture, call paths, or blast-radius questions, use `query_graph`, `shortest_path`, `get_node`, or `get_neighbors` (falling back to CLI `graphify query/path/explain` only if MCP is unavailable).
- **Skip for trivial edits**: Bypass Graphify when making single-file changes where the path and line numbers are already known.
- **Never read raw graph.json**: Do not load raw `graphify-out/graph.json` into context; rely on MCP tools or `GRAPH_REPORT.md`.
- **AST update**: Run `graphify update .` (local AST, zero LLM cost) after structural, multi-file code modifications before committing.
