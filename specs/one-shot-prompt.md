# ListenBrainz Audience Analysis - One-Shot Prompt

Build a local Streamlit application for an independent record label's catalog
analyst. The tool uses ListenBrainz listening data to distinguish a broad
observed audience from activity concentrated in a small number of heavy
listeners. This document is the complete product and technical specification.

## Vision

**User and decision.** Before a campaign-planning meeting, a catalog analyst
decides whether an artist's observed plays reflect reach across many accounts
or a smaller group of frequent listeners, and whether to introduce listeners
to more of the catalog or engage existing fans.

**Why.** Total plays alone can overstate audience reach. The tool puts plays,
distinct accounts, concentration, and the behavior of the heaviest accounts in
one reproducible view. It complements the label's own audience data:
ListenBrainz accounts are not the whole music market.

**Use cases.**

1. The analyst selects one or more artists and an inclusive UTC playback-date
   range, sees total plays, distinct accounts, and top-10-account share, then
   prioritizes artists or audiences for a campaign discussion.
2. The analyst turns on top-account exclusion, sees remaining activity while
   retaining original concentration, and decides whether activity depends on
   its heaviest accounts.
3. The analyst opens an artist's Top 10 listeners table, sees each account's
   plays, distinct tracks, most-played track, and that track's share, then
   distinguishes single-track replay from broader catalog exploration.
4. The analyst changes artists or dates and compares results under the same
   definitions, with source and coverage limits visible.

## Design

```text
Prepare once                 At app start                 On an interaction
raw .listens ──> Parquet ──> artist/date index ──> dashboard controls
                   manifest                         │
                                                    ▼
                      DuckDB loads selected artist/date rows only
                                                    │
                                                    ▼
                              pure pandas calculations -> result tables
                                                    │
                                                    ▼
                                  Streamlit tables, labels, empty states
```

### Design principles

1. **Prepare once; load a selected slice.** The checked raw dump has
   4,375,458 events and is 2.635 GB. Convert it to compact Parquet aggregates
   before app use; never load raw JSON into the dashboard.
2. **One job per piece.** Preparation owns raw data and identities; the loader
   opens prepared files; analysis owns metrics; views render results; the
   dashboard owns controls and session state. Each piece has a contract and is
   testable alone.
3. **One definition per metric.** Analysis calculates every metric from the
   unexcluded selected rows. Views only format returned values.
4. **Use playback time, not submission time.** A daily dump contains listens
   submitted that day, including historical imports. Filter the UTC time
   derived from `timestamp`; never infer play date from a folder or file name.
5. **Keep state and caches bounded.** Disk holds raw and prepared data. App
   memory holds only startup metadata, one selected slice, and bounded cached
   results. No user selections persist between visits.

### Pieces and hand-offs

| Piece | Job | Receives -> returns | Must not do |
|---|---|---|---|
| `src/prepare_data.py` | Validate, normalize, and aggregate raw events once. | Dump directory, alias map -> versioned Parquet, indexes, manifest, validation report | Render UI or calculate audience metrics |
| `src/load_data.py` | Read startup metadata and query a selected prepared slice. | Prepared source, valid artist/date request -> typed DataFrame | Read raw JSON, clean identities, calculate metrics, or inspect widgets |
| `src/analysis.py` | Calculate comparison, exclusion, and listener-detail tables. | Unexcluded selected rows, `top_n` -> result tables | Read files, query SQL, mutate inputs, or render UI |
| `src/views.py` | Render result tables, labels, coverage, and empty states. | Result tables, display context -> Streamlit output | Recalculate metrics, open files, or own controls/state |
| `dashboard.py` | Coordinate controls, validation, calls, caches, and session state. | TOML defaults, metadata, controls, returned tables -> current screen | Read data files directly or redefine identities/metrics |

## Shared contracts and definitions

### Prepared data

Preparation writes `prepared/<data_version>/`:

```text
counts/part-*.parquet
artist_index.parquet
account_index.parquet
manifest.json
validation.json
```

`counts` has exactly these columns. One row is one
`(playback_day_utc, artist_key, user_id, track_key)` combination; it represents
`play_count` raw listens, not one listen.

| Column | Type | Definition |
|---|---|---|
| `playback_day_utc` | date | UTC day derived from raw Unix-second `timestamp` |
| `artist_key`, `artist_label` | string | Prepared identity and display label |
| `user_id` | signed 64-bit integer | Positive ListenBrainz account identity |
| `track_key`, `track_label` | string | Track identity scoped to artist and display label |
| `play_count` | signed 64-bit integer | Positive count of represented valid events |

`artist_index.parquet` has one row per `artist_key`: `artist_label`, first and
last playback day, and total plays. `account_index.parquet` maps `user_id` to
an optional display label. `manifest.json` records source dump name/files,
checksums, submission bounds, preparation/schema/mapping versions, retained
playback bounds, row counts/bytes, and coverage text. Its version is the data
version for every cache key.

### Metric definitions

All analysis functions receive original, unexcluded rows for the same selected
artists and inclusive UTC date range. Sum `play_count`; never count prepared
rows.

| Measure or rule | Definition |
|---|---|
| Total plays | Sum of `play_count` for an artist. |
| Distinct accounts | Unique `user_id` values with positive plays for an artist. |
| Account plays | Sum of `play_count` for one artist/account across selected dates and tracks. |
| Account rank | Per artist, sort account plays descending then numeric `user_id` ascending; rank from 1. |
| Original top accounts | First `min(top_n, distinct_accounts)` ranked accounts per artist; ties do not expand the cutoff. |
| Top-10 share | Original top-account plays divided by total plays; unrounded fraction in `[0, 1]`. |
| Remaining activity | Remove original top accounts without reranking; then sum remaining plays and count accounts. |
| Most-played track | For one original top account and artist, sum by track; choose greatest count, tie by `track_key` ascending. |
| Most-played-track share | Winning track plays divided by that account's total plays; unrounded fraction in `[0, 1]`. |

The current product fixes `top_n = 10`. An account can be excluded for one
artist and retained for another. Views format fractions as percentages; they do
not round before analysis or ranking.

## Implementation details

### A. Project setup and local run

Create a Python project with `uv` and add `streamlit`, `pandas`, `duckdb`, and
`pyarrow`; add `pytest` for tests. The sibling dataset repository is
`../dataset_listenbrainz`. Use its documented downloader and unpacker to get a
daily dump; do not put downloaded raw data in Git.

```text
# from dataset_listenbrainz/
uv run python download_data.py
uv run --with zstandard python unpack_data.py

# from this project, after building the scripts
uv run --with duckdb --with pyarrow python src/prepare_data.py \
  --source ../dataset_listenbrainz/data/<unpacked-dump> \
  --output prepared/<data_version>
uv run streamlit run dashboard.py
```

The source path is explicit because daily dump names change. Never choose a
different dump automatically. The sample CSVs are for schema and test fixtures,
not production totals or market findings.

Use this structure:

```text
src/prepare_data.py
src/load_data.py
src/analysis.py
src/views.py
dashboard.py
settings.toml
prepared/                 # generated, gitignored
tests/
README.md
```

### B. Prepare and validate raw data - `src/prepare_data.py`

Input is UTF-8 JSON, one event per line, under the selected unpacked dump. Use
only these required raw fields: positive integer `user_id`, integer Unix-second
`timestamp`, nonempty `track_metadata.artist_name`, and nonempty
`track_metadata.track_name`; `user_name` is optional. `listened_at_utc` exists
in samples but is not required in raw JSON. Do not require MusicBrainz IDs or a
reference-table join.

For each event: require a JSON object; reject malformed JSON, booleans,
fractional timestamps, numeric strings, invalid/out-of-range IDs, and blank
artist/track labels with one recorded primary reason. Preserve Unicode; apply
NFC normalization and trim outer whitespace only. Do not fuzzy match, strip
accents, merge remixes/collaborations, deduplicate repeated listens, or discard
imported history.

Start with all valid artists. A reviewed, versioned alias-map file may map
aliases; identity mapping is the default and conflicting targets are errors.
For unmapped rows, `artist_key` is the normalized artist label; `track_key` is
compact JSON serialization of `[artist_key, normalized_track_label]`. Use this
name-based scheme even where a row happens to contain an ID, so mixed coverage
does not split artists.

Stream batches to disk, then use DuckDB to group by the prepared dimensions and
sum event counts. Configure a 1 GB DuckDB memory limit and temporary spill
directory; do not accumulate an unbounded Python dictionary or materialize raw
data in pandas. Write compressed Parquet and publish a version atomically only
after validation passes. Each run creates a new, previously unused
`prepared/<data_version>/`; never overwrite an existing version. Only then
atomically replace the `prepared/current` symlink to target the new version.
Keep older complete versions. Do not append across dumps without an explicit
overlap policy.

Build a small fixture first: three listens for account 1/artist A/track a, one
for account 1/A/track b, and two for account 2/A/track a on one UTC day. Expect
three grouped rows with counts `3`, `1`, and `2`, six total plays, and two
accounts. Also test a UTC-midnight boundary, same track title under different
artists, Unicode, absent optional IDs, invalid timestamp, and absent required
name.

For any run require:

- `raw_events = accepted_events + rejected_events` with mutually exclusive
  primary rejection reasons;
- `SUM(play_count) = accepted_events`, unique keys across shards, positive
  counts, and non-null required output fields;
- indexes and manifest agree with independent aggregates over `counts`.

For the team's checked 2026-09-14 dump under these rules, expect 4,375,458
accepted events, zero rejected events, and 21,673 distinct valid accounts. If a
different source is selected, measure it and record actual output size, elapsed
time, and peak memory rather than forcing these values.

### C. Loader - `src/load_data.py`

The loader is the only application-time code that opens prepared data. At
startup it reads the small artist index and manifest. On a valid request it
uses one parameterized DuckDB query to return the seven prepared columns in the
shared order as a pandas DataFrame.

```python
@dataclass(frozen=True)
class PreparedSource:
    rows_path: Path
    artist_index_path: Path
    coverage_path: Path
    version: str

@dataclass(frozen=True)
class LoadRequest:
    artist_keys: tuple[str, ...]
    first_day_utc: date       # inclusive
    last_day_utc: date        # inclusive

def load_startup(source: PreparedSource) -> StartupMetadata: ...
def load_rows(source: PreparedSource, request: LoadRequest) -> pd.DataFrame: ...
def load_account_labels(source: PreparedSource, user_ids: list[int]) -> dict[int, str]: ...
```

Validate at least one exact artist key from the index; deduplicate repeated
keys while keeping display order. Require `first_day_utc <= last_day_utc` and
both dates within the manifest's observed playback bounds. Require matching
source/manifest versions and valid prepared schema/counts. A valid no-match
request returns a typed empty DataFrame; invalid input is a clear error.

```sql
SELECT playback_day_utc, artist_key, artist_label, user_id,
       track_key, track_label, play_count
FROM read_parquet(?)
WHERE artist_key IN (SELECT unnest(?))
  AND playback_day_utc >= ?
  AND playback_day_utc < ? + INTERVAL 1 DAY
ORDER BY playback_day_utc, artist_key, user_id, track_key
```

Bind every value. If DuckDB cannot bind the key list this way, register the
validated key list as a small relation and join it. Never interpolate text or
fall back to loading all rows in pandas. The exclusive upper bound makes the
last selected UTC day inclusive. First run a parameterized count with these
same predicates. Compare it with a request-row limit set from actual benchmark
measurements. If it exceeds the limit, raise a clear error asking the analyst
to select fewer artists or a shorter date range; do not load or show a partial
result.

After analysis returns listener-detail rows, the dashboard calls
`load_account_labels` with only the distinct `user_id` values in that detail
table. The loader reads just those labels from `account_index.parquet` and the
dashboard passes the mapping to views. A missing label displays as its
`user_id`. Views never read files.

Cache startup metadata by source version/file identity and selected rows by
`(version, sorted unique artist keys, first day, last day)`. The loader cache
does not include exclusion, `top_n`, or detail artist. Benchmark narrow and
broad slices against the actual prepared output before setting a hard request
limit; report returned rows, summed plays, time, and peak memory. The dashboard
captures one `PreparedSource` version per request; its data, labels, result
context, and cache keys must all use that version. For a later cloud deployment,
replace local Parquet paths with mounted or DuckDB-readable object storage
inside `PreparedSource`; preserve request and DataFrame contracts.

### D. Analysis - `src/analysis.py`

Implement stateless, pure functions. They validate the shared schema, reject
null/inconsistent labels, invalid IDs/counts, missing columns, booleans or
nonpositive `top_n`, detect overflow, and never mutate the input.

```python
def compare_artists(rows: pd.DataFrame, top_n: int = 10) -> pd.DataFrame: ...
def remaining_activity(rows: pd.DataFrame, top_n: int = 10) -> pd.DataFrame: ...
def listener_detail(
    rows: pd.DataFrame, artist_key: str, top_n: int = 10
) -> pd.DataFrame: ...
```

Return typed, empty tables for valid empty input. Nonempty artist tables are
ordered by `artist_key`; detail is ordered by rank.

| Function | Returned columns |
|---|---|
| `compare_artists` | `artist_key`, `artist_label`, `total_plays`, `distinct_accounts`, `top_account_plays`, `top_account_count`, `top_10_share` |
| `remaining_activity` | `artist_key`, `artist_label`, `remaining_plays`, `remaining_accounts`, `excluded_plays`, `excluded_accounts`, `original_top_10_share` |
| `listener_detail` | `artist_key`, `artist_label`, `rank`, `user_id`, `plays`, `distinct_tracks`, `most_played_track_key`, `most_played_track_label`, `most_played_track_plays`, `most_played_track_share` |

Account display labels are optional metadata, not identities. The loader looks
them up only for returned detail IDs; views show the supplied label or `user_id`.

Use pandas grouping and deterministic sorting only on the loader's bounded
slice. Detail grouping is only for the requested artist's original top
accounts. Reuse intermediates within a request but do not add global DataFrame
caches; the dashboard coordinates bounded cache ownership.

Test functions with this single-day weighted fixture, where labels equal keys:

| Artist | Account | Track | `play_count` |
|---|---:|---|---:|
| A | 1 | a | 3 |
| A | 1 | b | 3 |
| A | 2 | a | 4 |
| A | 3 | c | 4 |
| B | 1 | d | 1 |
| B | 2 | e | 5 |

With `top_n=2`, A has 14 plays, 3 accounts, 10 top-account plays, and share
`10/14`; B has 6 plays, 2 accounts, and share `1.0`. A's tied accounts 2 and 3
each have four plays, so numeric ID 2 ranks second. With `top_n=1`, excluding
A's ID 1 leaves 8 plays/2 accounts; excluding B's ID 2 leaves 1 play/1 account.
For A detail with `top_n=2`, ID 1 is first with 6 plays, 2 tracks, track a, and
track share `0.5`; ID 2 is second with 4 plays, 1 track, and share `1.0`.
Test cross-day aggregation, shuffled input, fewer than 10 accounts, valid empty
input, invalid input/options, and input immutability. For every nonempty artist
assert `total_plays = excluded_plays + remaining_plays` and the analogous
account identity.

### E. Views - `src/views.py`

Views render only tables and explanatory text; leave minor styling and table
component choice to the implementer. They receive analysis tables plus display
context containing selected UTC dates, exact source dump/window, observed
playback bounds, coverage text, and optional account labels.

```python
def render_comparison(
    comparison_table: pd.DataFrame,
    remaining_table_or_none: pd.DataFrame | None,
    context: DisplayContext,
) -> None: ...

def render_listener_detail(
    detail_table: pd.DataFrame,
    context: DisplayContext,
) -> None: ...
```

- The comparison table has one artist per row and clearly labels total plays,
  distinct accounts, and top-10 share. When exclusion is on, add remaining
  plays/accounts while retaining original concentration.
- The detail table shows original top accounts in analysis-provided order with
  account, plays, distinct tracks, most-played track, and track share. With
  fewer than 10 accounts, say that all available accounts are shown. Use the
  account-label mapping supplied by the dashboard, or show `user_id`.
- Keep every selected artist visible. For a selected artist absent from analysis
  results, show `0` plays, `0` accounts, N/A top-10 share, and **No observed
  activity in selected dates.** This is a no-activity result, not a load error.
- Before a valid request, render an instruction rather than metrics. When
  exclusion leaves no activity, show zero remaining activity and explain that
  original top accounts accounted for all observed activity.
- Every result view shows selected playback dates and exact source dump/window.
  State that results describe observed ListenBrainz accounts, not the whole
  market, and that a submission dump may include imported history; do not imply
  complete date coverage.

### F. Dashboard and settings - `dashboard.py`, `settings.toml`

Use Streamlit with sidebar controls, a comparison area, and listener detail
below it. Keep shared defaults in this TOML file:

```toml
[dashboard]
title = "Artist audience comparison"
default_artist_keys = []
default_window_days = 30
exclude_top_accounts = false
top_n = 10

[data]
prepared_dir = "prepared/current"

[cache]
max_entries = 4
ttl_seconds = 900
```

The cache values are provisional starting bounds, not performance claims.
`top_n` must equal `10`; reject settings with any other value so calculations
match every **Top 10** label.

At startup, read and validate TOML, call `load_startup`, initialize state once,
and draw controls without loading a selected data slice. With no default artist
keys, the first screen says **Choose at least one artist to compare** and shows
the source/coverage note. If defaults are configured, discard unavailable ones
with a clear notice. Default dates use `dashboard.default_window_days`: include
both dates, ending at the latest observed playback day and starting
`default_window_days - 1` days earlier, clipped to the earliest observed day.
This is not a completeness claim. Resolve `data.prepared_dir` once per request
to a completed prepared version containing the required manifest and indexes;
fail clearly if it is absent or incomplete. Keep that version for the request's
rows, labels, context, and caches even if `prepared/current` changes.

| Control or display | Required behavior |
|---|---|
| Artist multiselect | One or more exact `artist_key` values from the startup index; show `artist_label`, adding a short key when labels collide. |
| Playback-date range | Label **Playback dates (UTC)**; both days inclusive and constrained to observed bounds. |
| Exclusion toggle | Label **Exclude each artist's top 10 accounts**; default off; explain per-artist ranking before exclusion. |
| Detail | Choose a currently selected artist and press **Top 10 listeners**; retain detail across reruns until closed or its artist is removed. |
| Selection and coverage | Show artists, inclusive dates, exclusion status, source dump/window, and coverage note alongside results. |

Store selected keys, dates, exclusion, detail artist/open status, and prepared
data version in `st.session_state`. Use stable widget keys. Do not reset valid
selections on a Streamlit rerun or write them to disk. If version changes,
invalidate old results, reconcile controls against new metadata, and notify the
user of changed selections.

On a valid request, load selected rows, then call `compare_artists`. When
exclusion is on, also call `remaining_activity`; opening detail calls
`listener_detail` on the same **unexcluded** rows. Pass returned values and
context unchanged to views. Also pass selected-artist metadata so views can add
no-activity rows for artists absent from analysis results. For open detail,
load names only for returned detail IDs and pass them to views. A changed
artist/date/version clears stale results; changing only exclusion reuses
selected rows. A loading indicator is required. If the loader rejects an
oversized request, show its fewer-artists/shorter-range message; never silently
truncate.

Handle no selection; incomplete, reversed, or unavailable dates; selected
artists with no activity; fewer than 10 accounts; all activity excluded;
missing/incompatible settings, metadata, or prepared data; loader failure; and
oversized requests. Data-access failures are errors, never no-activity results.
Do not expose raw tracebacks in the main screen.

## Data-quality rules

- A raw daily file is organized by submission date, not playback date; filter
  `timestamp`/derived UTC day and show the selected date range.
- Do not infer market-wide behavior or a complete historical period from one
  dump. Keep its source name, submission window, observed playback bounds, and
  coverage warning visible.
- User ID is account identity; user name is an optional display label.
- Artist/track fields are client-supplied free text. Preserve them
  conservatively; documented aliases may change identity only in preparation.
- Optional recording IDs are sparse. Do not require them or use sparsely joined
  reference tables as the main source.
- Repeated events are valid listening activity. Do not deduplicate silently;
  record suspicious cases for a later explicit policy.
- The `dataset_listenbrainz/sample/` tables are independently sampled. Use them
  for field/schema and regression checks, not cross-table joins or published
  market estimates.

## Build order

1. Create the project, settings, typed contracts, tiny fixtures, and tests.
2. Implement raw validation, deterministic keys, bounded staging/aggregation,
   indexes, manifest, version publication, and preparation acceptance checks.
3. Implement startup metadata and parameterized DuckDB loading against a small
   prepared fixture, request-size preflight, detail-only label lookup, and its
   version-aware selected-row cache.
4. Implement and test pure analysis functions on the weighted fixture.
5. Implement rendering functions and their no-selection, no-match, small-top-
   group, and all-excluded states.
6. Implement dashboard controls, orchestration, session behavior, and bounded
   cache coordination.
7. Prepare an actual dump, benchmark narrow and broad requests, set a measured
   request limit if needed, and write the README with setup/run instructions.

## Done when

`uv run pytest` passes and all of the following hold:

1. Preparation reconciles accepted/rejected raw events, preserves weighted
   counts, and writes a new immutable version without changing older versions.
   `prepared/current` changes only after validation; the small fixture and
   source-baseline checks pass.
2. Loader returns only requested artists and inclusive UTC dates, including the
   first and last days; unknown keys, reversed dates, schema/version errors,
   null identities, and invalid counts fail clearly; no-match is typed empty.
   A request over the measured limit asks for fewer artists or a shorter range
   before pandas loads rows, with no partial result.
3. A prepared sample derived from `sample/listens_20260904.csv` sums to 21,276
   plays. Its BTS request for 2026-09-03 includes account 171560's `Come Over`
   aggregate with `play_count == 9`; a 2022-12-08 request can include Trevor
   Sewell & Janis Ian while a 2026 submission-day filter cannot. This proves
   weighted counting and playback-time filtering.
4. The analysis fixture produces the specified totals, deterministic account and
   track ties, original top-account detail while exclusion is enabled, and
   unchanged inputs.
5. On first visit, the app shows controls and coverage text without a selected-
   row query. Selecting two artists and dates sends matching context/tables to
   views. An inactive selected artist stays visible with `0` plays, `0`
   accounts, N/A share, and **No observed activity in selected dates.**
   Toggling exclusion retains original concentration; opening detail uses
   unexcluded rows and loads labels only for shown IDs, falling back to ID.
   Changing/removing selections creates no stale detail.
6. Each empty, error, fewer-than-10, and all-excluded state is clear and never
   invents a zero share or presents partial data as complete. A loading failure
   is visibly different from no observed activity.
7. Repeating a request can reuse caches; changing artist, date, or data version
   cannot reuse incompatible rows/results. One request uses one captured data
   version for rows, labels, context, and caches. Startup does not load raw
   data; a measured accepted interaction fits the target laptop's memory.
8. A fresh clone can prepare a chosen downloaded dump and start the application
   with the documented commands. README explains the measures, local setup/run,
   and coverage limitation.
