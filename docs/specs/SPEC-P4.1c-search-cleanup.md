# SPEC-P4.1c: Search coding standards

**Step:** P4.1c · **Status:** done · **FINAL_PLAN:** §6.3 · **Builds on:** SPEC-P4.1, SPEC-P4.1b

## Goal and scope
Make the search package's public scan and configuration interfaces explicit while preserving indexing and watcher behavior.
No schema, ranking, security, or feature changes.

## Contract
`scan()` performs an incremental scan; `full_scan()` re-lists all entries. `rebuild()` clears and fully scans.
`IndexOptions` groups tunable writer, scan and query settings, including `query_budget_s`; `IndexEnvironment`
groups injected dependencies and `SearchFilters` groups query filters. Existing root selection,
progress and cancellation behavior remain unchanged. Scheduled full rescans call `full_scan()`.

## Design and safety
Keep the existing bounded writer and thread-pool behavior, deny-list, and scan lock. No new dependencies or migration.
Use slotted value objects for search data classes. `DenyList` retains a dictionary for its cached properties.
Update the benchmark and package documentation with the API.

## Tests and acceptance
- [x] Existing search index and live watcher tests pass with the updated API.
- [x] A full scan catches in-place changes; incremental scan still skips unchanged directories.
- [x] The scheduled job selects the correct method and retains cancellation and retry behavior.
- [x] Lint and package boundary tests pass; docs match the implemented API.
- [x] Review the remaining internal search interfaces against CODING_RULES.
