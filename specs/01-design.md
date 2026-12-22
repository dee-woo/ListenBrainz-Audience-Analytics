# 01 — Team design and division of work

**Status:** proposed synthesis for the team's discussion. The five assignments below are a draft; the team should confirm the choices and rebalance the work together before pushing this file.

## Vision and use cases

Help an independent label's catalog analyst compare observed ListenBrainz activity before a campaign-planning meeting. The tool should show whether an artist's plays come from many accounts or are concentrated among a few listeners, and whether those frequent listeners explore several tracks or repeat one. Results describe the selected ListenBrainz dump, not the whole music market.

1. Choose one or more artists and a playback-date range; compare total plays, distinct accounts, and the share of plays from the top 10 accounts.
2. Exclude each artist's top accounts and inspect the remaining activity while keeping the original concentration visible.
3. Open an artist's Top 10 listeners view to see each account's plays, distinct tracks, most-played track, and share of plays from that track.
4. Change artists or dates and compare results under the same definitions, with source and coverage limits visible.

## Chosen design and trade-offs

| Question | Proposed choice | Reason and cost |
|---|---|---|
| Clear pieces | One piece per job: prepare, load, analyze, display, and orchestrate. | Each can be specified and checked on its own. There are more files and the team must agree on contracts. |
| Simple connections | Contracts between pieces: preparation writes prepared data; loader returns selected rows; analysis receives rows and returns tables; views display those tables; dashboard owns controls and orchestration. | File access, calculations, and screen code stay independent. The dashboard must pass data and requests explicitly. |
| Local changes | Put defaults and shared options in TOML. Keep stateless calculations as functions; use a shared view class contract if view-specific settings or multiple view implementations justify it. | Avoids repeated definitions while keeping the first version simple. The team should avoid adding classes just for the pattern. |
| Real-world operation | Prepare once, query selected artists and dates with DuckDB, and cache bounded results. | The supplied overview reports about 2.6 GB unpacked for its profiled dump. Loading all raw data into the dashboard is a poor default. Preparation and query waits are the cost. Measure the team's actual dump before setting cache limits. |

## Diagram: pieces, hand-offs, owners, and run timing

```mermaid
flowchart LR
  subgraph A["① PREPARE · once ahead of time"]
    direction TB
    RAW[("Raw ListenBrainz dump")]
    PREP["02-data.md · Zimeng\nPrepare + validate\nBounded-memory processing"]
    DATA[("Prepared Parquet\nplay_count · UTC day\nartist · account · track")]
    RAW --> PREP --> DATA
  end

  subgraph B["② START · app launch"]
    direction TB
    CFG[("settings.toml")]
    META[("Artist/date index\ncoverage manifest")]
    DASH["06-dashboard.md · Tara\nControls + orchestration\nArtist · UTC dates · exclude · detail"]
    CFG --> DASH
    META --> DASH
  end

  subgraph C["③ INTERACT · artist/date change or view action"]
    direction TB
    LOAD["03-loader.md · Derek\nDuckDB query\nSelected artists + UTC date range"]
    CALC["04-analysis.md · Amyle\nPure calculations\nCounts · top 10 · exclusion · detail"]
    VIEW["05-views.md · Vishnu\nTables / charts + labels\nNo file access or metric logic"]
    LOAD -->|"selected rows + play_count"| CALC
    CALC -->|"result tables"| VIEW
  end

  PREP -->|"prepared files + metadata"| META
  DASH -->|"validated artist/date request"| LOAD
  DATA --> LOAD
  DASH -->|"top_n + exclusion + detail artist"| CALC
  VIEW -->|"rendered results"| DASH

  classDef source fill:#edf2f7,stroke:#526579,color:#172b4d,stroke-width:1.5px;
  classDef prep fill:#dff3ee,stroke:#16836b,color:#123c35,stroke-width:2px;
  classDef app fill:#e8eaff,stroke:#5b61c9,color:#24265a,stroke-width:2px;
  classDef compute fill:#fff0d8,stroke:#bd7412,color:#593808,stroke-width:2px;
  classDef display fill:#fce5ef,stroke:#bb477a,color:#542239,stroke-width:2px;
  class RAW,DATA,CFG,META source;
  class PREP prep;
  class DASH app;
  class LOAD,CALC compute;
  class VIEW display;
```

**How to read it:** preparation runs before app use. Startup reads only settings and small metadata. The dashboard sends the selected artists and UTC dates to the loader; the loader queries prepared rows; analysis returns tables; views render them. The dashboard coordinates each interaction. Only preparation reads raw dumps, and only the loader reads prepared files during app use. Analysis and views do not read files or inspect dashboard state.

## Piece contracts and proposed owners

| File / proposed owner | Receives → returns | Responsibility and run timing |
|---|---|---|
| `02-data.md` — Zimeng | Raw `.listens` dump, source metadata, approved mappings → typed prepared Parquet, artist/date index, coverage manifest, validation report | Read in bounded batches; derive UTC playback day from Unix `timestamp`; retain needed fields; conservatively normalize names; measure source and output. Runs once per dump or when preparation rules change. Include data checks so this is a substantive piece. |
| `03-loader.md` — Derek | Prepared data location/version and validated artist/date request → matching rows with stable schema and `play_count`; small index/coverage metadata at startup | Use DuckDB and apply artist/date predicates in the query. Return only the selected data. Measure representative narrow and broad requests. Startup loads small metadata; selected rows load when artist/date choices change. |
| `04-analysis.md` — Amyle | Selected rows plus `top_n` and exclusion settings → comparison, ranking, remaining-activity, and listener-detail tables | Define each metric once. Functions receive DataFrames and return tables without mutating inputs, drawing UI, or reading files. Run on a changed analysis request; cache repeat inputs. |
| `05-views.md` — Vishnu | Result tables and display settings → readable comparison and listener-detail views | Render results with clear units, coverage note, labels, and empty states. No file access or independent metric calculations. Render on each interaction. |
| `06-dashboard.md` — Tara | TOML defaults, startup metadata, user controls, and returned result tables → validated requests, coordinated calls, rendered app state | Own Streamlit controls and session state: artists, UTC date range, exclusion toggle, and detail artist. Call loader and analysis, then hand results to views. Runs at startup and each interaction; does not open data files or reimplement metrics. |

The filenames are the piece-specification files, not a claim that those application components have already been implemented. The proposed owners are not yet a team decision. Confirm that five-way split is fair and fits each person's preference before finalizing it.

## Shared data shape and metric definitions (proposed)

**Prepared rows:** `playback_day_utc`, `artist_key`, `artist_label`, `user_id`, `track_key`, `track_label`, and positive integer `play_count`. Each row represents the count of reported listens for one UTC day, artist, account, and track. Keep account display labels in a separate index keyed by `user_id`. Analysis must sum `play_count`; counting prepared rows would undercount plays.

1. **Play and account:** A play is a valid reported ListenBrainz event, represented by one event or included in `play_count`. A distinct account is a unique non-missing `user_id` with positive plays.
2. **Playback dates:** Derive UTC playback dates from Unix-second `timestamp`, never from the submission dump's filename/date. Include the selected first and last whole UTC days (query through, but excluding, midnight after the last day). Record submission coverage separately from observed playback-date bounds.
3. **Top 10 and concentration:** Rank accounts separately for each artist and selected period by summed plays descending, then `user_id` ascending for ties; take up to 10. Top-10 share is their plays divided by all selected plays for that artist. If there are no plays, show N/A for the share.
4. **Exclusion:** Identify top accounts before exclusion. Exclude those accounts from that artist's remaining-activity calculation, without reranking. Keep original concentration visible and label remaining plays/accounts. Exclusion is per artist, so an account can be excluded for one selected artist and retained for another.
5. **Listener detail:** For each original top account, show plays, distinct tracks, most-played track, and that track's share of the account's plays for the selected artist and period. Break tied track counts by `track_key` ascending.
6. **Identity and cleaning:** Prefer reliable IDs when coverage supports them; otherwise use reviewed aliases and conservative normalization. Do not silently merge ambiguous artist/track names or drop listens just because an optional MusicBrainz ID is missing. Document malformed rows and matching decisions.
7. **Coverage and history:** Show the exact source dump/window and explain that a submission dump may contain imported older history. A selected playback-date range is not necessarily complete coverage for that period. Do not deduplicate genuine repeated plays; investigate suspected duplicate submissions separately.
8. **Empty cases:** Fewer than 10 accounts means show all available accounts. If exclusion leaves no plays, show zero remaining activity with a clear explanation. With no matching rows, show an empty state rather than implying a zero share.

## Preparation, caching, and checks

Preparation should use bounded-memory parsing/aggregation and write intermediate aggregates to disk if needed; streaming input alone does not guarantee bounded memory if an in-memory grouping grows without limit. Prepare counts by UTC day, artist, account, and track so date filtering and listener detail remain possible. The team must decide whether to restrict preparation to a reviewed label catalog or keep all artists available.

At startup, load TOML settings, artist/date indexes, and coverage metadata. On artist/date change, DuckDB returns only selected prepared rows. Cache keys should include prepared-data version and the artist/date request; analysis results also depend on `top_n` and exclusion. Keep only selected rows and result tables in app memory. No personal selections need to persist between visits; prepared data and settings stay on disk.

The piece files should specify checks: reconcile valid input listens with summed prepared `play_count`; report excluded records, date bounds and measured file sizes; verify loader date boundaries and that it returns only requested artists/dates; test calculations on a small hand-worked table with multiple artists, repeated tracks, ties, fewer than 10 accounts, and no plays; confirm display labels match returned metrics; walk through all four use cases.

## Decisions for the team to confirm

- Confirm the choices above and the five owners/files together; adjust the division if it is not roughly even.
- Confirm all artists versus a reviewed Merge Records catalog and aliases.
- Confirm aggregated prepared rows versus raw event rows. If aggregating, downstream play totals must sum `play_count`.
- Confirm ranking tie rules and exclusion behavior. The draft uses per-artist top 10 before exclusion.
- Confirm conservative identity/normalization rules and the coverage warning shown in the app.
- Measure the actual team's dump and prepared output before choosing cache limits or making speed claims; reported sizes in the individual analyses refer to differing dump dates/sources.
