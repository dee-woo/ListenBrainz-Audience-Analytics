# 03 - Loader

**Owner:** Derek
**Application file:** `src/load_data.py`

## What the real data requires

The loader must work from prepared Parquet, not load the raw `.listens` file into pandas. The files supplied with the project show why:

| Evidence checked | Result | Design consequence |
|---|---:|---|
| Team's current unpacked `.listens` file | 4,375,458 JSON lines; 2,635,124,528 bytes | Query a prepared subset instead of loading the full file at app startup. |
| Profiled daily file in `data_overview_listenbrainz.md` | 4,411,662 listens, 22,516 accounts, 56 flattened columns | Size and number of fields require column selection and predicate pushdown. |
| `sample/listens_20260904.csv` | 21,276 event rows, 56 columns, 4,060 accounts | The sample is suitable for loader checks, not population estimates. |
| Playback times in that sample | 2005-02-13 through 2026-09-03 UTC | Filter on the event `timestamp`, never the dump folder or submission date. |
| Sample rows with `ai_recording_mbid` | 654 of 21,276 (3.07%) | A MusicBrainz ID cannot be required for a row to load. |
| Profiled source rows with `ai_recording_mbid` | 142,102 of 4,411,662 (3.22%) | Reference tables are optional join partners, not the main source of artist coverage. |

The daily listens data has one reported play per raw row. `user_id`, `timestamp`, `artist_name`, and `track_name` are present on every row in the profiled file. Artist and track names are client-supplied text. Preparation owns identity rules and converts events into daily counts. The loader preserves those prepared keys and never invents a new match.

## Sample of the supplied data

These rows are from `sample/listens_20260904.csv`:

| `user_id` | `listened_at_utc` | `artist_name` | `track_name` | `ai_recording_mbid` | `recording_msid` |
|---:|---|---|---|---|---|
| 3277 | 2022-12-08 21:14:53 | Trevor Sewell & Janis Ian | Fade to Grey | missing | aa7a935a-7a3e-4158-8c4a-1300cb989406 |
| 21830 | 2024-12-21 11:38:00 | Dutch Melrose | Slide | missing | 85ff1b6e-fbf8-421e-9c9f-7b4f9fc46c30 |
| 137870 | 2023-12-09 18:22:03 | Three Days Grace | Fallen Angel | missing | 072295dc-f961-4e27-a213-89b420dc2fa2 |
| 131030 | 2026-09-03 15:06:54 | The Kid Laroi | GIRLS | e6569d42-aed9-4294-8088-741b8c9821bd | 75754929-8c23-4790-b9a8-6f5058f3c46b |

The sample also contains nine BTS `Come Over` events for account `171560` on 2026-09-03. After preparation, those events should be represented by a row like this, using the artist and track keys assigned by the preparation piece:

| `playback_day_utc` | `artist_key` | `artist_label` | `user_id` | `track_key` | `track_label` | `play_count` |
|---|---|---|---:|---|---|---:|
| 2026-09-03 | prepared BTS key | BTS | 171560 | prepared Come Over key | Come Over | 9 |

This example is why analysis must sum `play_count`. Counting prepared rows would report one play instead of nine.

## Job and boundary

The loader is the only application-time piece that opens prepared data files. It has two jobs:

1. At app startup, read the small artist/date index and coverage manifest used to build controls and display the data warning.
2. When the artist or date selection changes, use DuckDB to return only matching prepared rows as a pandas DataFrame.

It does not read raw JSON, clean artist or track names, join optional reference tables, calculate top listeners, inspect Streamlit controls, or render results. Preparation owns raw data and identities. Analysis owns metrics. The dashboard owns user state.

## Contract

```python
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import pandas as pd

@dataclass(frozen=True)
class PreparedSource:
    rows_path: Path          # prepared Parquet file or directory
    artist_index_path: Path  # small Parquet table of available artists and date bounds
    coverage_path: Path      # JSON or TOML manifest written by preparation
    version: str             # changes when prepared data or preparation rules change

@dataclass(frozen=True)
class LoadRequest:
    artist_keys: tuple[str, ...]
    first_day_utc: date      # inclusive
    last_day_utc: date       # inclusive

@dataclass(frozen=True)
class StartupMetadata:
    artists: pd.DataFrame
    coverage: dict

def load_startup(source: PreparedSource) -> StartupMetadata: ...
def load_rows(source: PreparedSource, request: LoadRequest) -> pd.DataFrame: ...
```

`load_startup` returns an `artists` table with `artist_key`, `artist_label`, `first_day_utc`, and `last_day_utc`. Its `coverage` dictionary retains the source dump name, preparation version, raw and prepared row counts, summed plays, observed playback bounds, excluded-row counts, and coverage warning.

`load_rows` returns exactly these columns in this order:

| Column | Required type | Rule |
|---|---|---|
| `playback_day_utc` | date or midnight-normalized `datetime64[ns]` | Derived by preparation from Unix `timestamp` in UTC. |
| `artist_key` | string/category | Exact prepared identity used for selection and grouping. |
| `artist_label` | string/category | Display label; may not be unique. |
| `user_id` | integer or string matching preparation | Non-missing account identity. |
| `track_key` | string/category | Exact prepared track identity. |
| `track_label` | string/category | Display label; may not be unique. |
| `play_count` | positive integer | Number of raw listen events represented by the row. |

One returned row is one UTC day, artist, account, and track combination. A valid request with no matches returns an empty DataFrame with the same columns and types.

## Validation

Before querying:

1. Require at least one nonblank `artist_key`. Accept only exact keys in the startup index. Remove repeated keys while preserving request order.
2. Require `first_day_utc <= last_day_utc` and require both dates to fall within the manifest's observed playback bounds.
3. Require the source version to match the manifest version and require all seven prepared columns.
4. Reject null identity fields and nonpositive or noninteger `play_count` values. Do not substitute labels for missing keys.
5. Treat no matching rows as an empty result, not a loading error.

## Query only the requested slice

Use one parameterized DuckDB query so Parquet performs column selection and artist/date filtering before conversion to pandas:

```sql
SELECT
    playback_day_utc,
    artist_key,
    artist_label,
    user_id,
    track_key,
    track_label,
    play_count
FROM read_parquet(?)
WHERE artist_key IN (SELECT unnest(?))
  AND playback_day_utc >= ?
  AND playback_day_utc < ? + INTERVAL 1 DAY
ORDER BY playback_day_utc, artist_key, user_id, track_key
```

Bind the prepared path, validated artist-key list, first day, and last day as parameters. Never insert user text into SQL. If the installed DuckDB version cannot bind the key list in this form, register the validated keys as a small relation and join it. Do not fall back to reading all rows into pandas.

The end day is inclusive. The query uses midnight after `last_day_utc` as the exclusive upper boundary. It filters `playback_day_utc`, which comes from the raw event timestamp, not the daily dump's submission date.

The loader does not use `meta_*`, `spark_*`, or `pop_*` samples at runtime. Those files contain June 2025 reference data or lifetime popularity counts. Their independently drawn samples join sparsely to the listens sample, and only a small share of listens has the needed MBID. If preparation later enriches rows from the full reference tables, the loader contract stays unchanged.

## Files, memory, and caching

- Disk holds prepared Parquet, the artist index, and the coverage manifest.
- App startup holds only the small index and manifest in memory.
- An interaction holds only its selected row slice and downstream result tables. It never holds the full raw file.
- Cache startup metadata by preparation version and file identity.
- Cache selected rows by `(source.version, sorted unique artist keys, first_day_utc, last_day_utc)`.
- `top_n`, exclusion, and detail-artist settings do not belong in the loader cache key because they do not change the loaded rows.
- Changing the preparation version must invalidate every cached slice.
- Benchmark the team's prepared output before setting a maximum slice or cache count. Record returned rows, summed plays, elapsed time, and peak memory for narrow and broad requests.

For a later cloud deployment, paths may become mounted or DuckDB-readable remote Parquet locations. Keep that change inside `PreparedSource`; the request and returned DataFrame contracts remain the same.

## Build order

1. Define the source, request, result schema, and validation errors.
2. Build `load_startup` and verify the manifest and artist index.
3. Build the parameterized DuckDB query against a prepared sample Parquet file.
4. Enforce the returned column order and types, including the empty result.
5. Add version-aware caching.
6. Reconcile the loader against the supplied sample, then benchmark the actual prepared output.

## Checks using the supplied sample

Prepare `sample/listens_20260904.csv` with the same rules as the full file, then require all of these checks to pass:

1. The input has 21,276 event rows. The prepared rows' `play_count` sums to **21,276**; no play disappears because its MusicBrainz ID is missing.
2. Grouping the supplied sample by UTC day, raw artist name, `user_id`, and raw track name as a temporary identity check produces **21,011 groups**, still summing to 21,276 plays. There are **203 groups** with `play_count > 1`; the largest count is **9**.
3. A request for the prepared BTS key on 2026-09-03 includes account 171560's `Come Over` row with `play_count == 9`.
4. A request whose date range includes 2022-12-08 can return the Trevor Sewell & Janis Ian row. A request restricted to the 2026 submission day cannot return it. This proves filtering uses playback time.
5. Several artist/date requests match an independent DuckDB query in returned row count and `SUM(play_count)`.
6. The first and last selected UTC days are both included. An unknown artist key, reversed dates, version mismatch, missing required column, null key, or invalid `play_count` raises a specific error.
7. An artist/date combination with no matches returns a typed empty DataFrame.
8. Repeating the same request uses the cache. Changing an artist, date, or source version reloads. Changing only `top_n` or the exclusion toggle does not.
9. A measured run on the actual prepared data confirms that startup loads only metadata and each request loads only the selected slice. Save the timing and peak-memory results for the team's final prompt.
