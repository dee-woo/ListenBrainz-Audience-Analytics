# 02 — Prepare and validate the ListenBrainz data

**Owner: Zimeng.** This is the data-preparation specification for the team's one-shot prompt, following 01-design.md. It describes what the coding agent should build. The source measurements below have been checked; the preparation pipeline and its outputs have not yet been implemented.

## Job and contract

Prepare the data once before the dashboard runs. Convert raw ListenBrainz events into compact daily artist/account/track counts, with indexes and a coverage manifest. This preserves the detail needed for artist comparisons, per-artist top accounts, exclusion, and listener track variety while keeping raw JSON out of interactive app memory.

**Receives:** an explicit unpacked daily-dump directory from `dataset_listenbrainz`, preparation settings, and an optional reviewed alias map.

**Writes:** versioned Parquet counts, small artist/date and account-label indexes, a coverage manifest, and a validation report. Derek's loader reads these outputs; Tara's dashboard gets choices and coverage through the loader. Analysis sums `play_count` to recover plays.

Preparation owns raw-file parsing, identity rules, and source validation. It runs again when the selected source or those rules change. It does not rank listeners, exclude top accounts, calculate audience metrics, or run inside a dashboard click.

## 1. Actual source and verified evidence

The dataset repository is `dataset_listenbrainz`, beside the team project in `~/dso576`.

The checked source is:

```text
 data/listenbrainz-listens-dump-2661-20260914-000002-incremental/
 ├── START_TIMESTAMP
 ├── END_TIMESTAMP
 ├── SCHEMA_SEQUENCE
 └── listens/2026/9.listens
```

| Full-file measurement | Observed value |
|---|---:|
| Raw JSON lines / reported events | 4,375,458 |
| Raw `.listens` bytes | 2,635,124,528 (2,635.1 decimal MB) |
| Distinct valid numeric `user_id` values | 21,673 |
| Rows passing the required-field rules in section 3 | 4,375,458 |
| Malformed JSON or invalid required fields | 0 |
| Earliest observed playback time, UTC | 2005-02-13 23:50:01 |
| Latest observed playback time, UTC | 2026-09-14 00:39:47 |

The dump's own metadata reports submission boundaries of `2026-09-13 00:00:02.437391+00:00` and `2026-09-14 00:00:02.652470+00:00`. These are separate from playback times; some playback timestamps fall beyond that end boundary. Do not clip events to the submission window or silently infer that the manifest defines playback coverage.

These measurements came from streaming the full local raw file on 2026-10-14. They are not the overview's September 4 figures or the sample CSV's totals. A different selected dump must be measured again. Prepared row counts, Parquet size, and preparation memory/time must be reported after implementation rather than guessed.

The supplied downloader and unpacker obtain/extract the source. They do not perform this preparation. `inspect_listens.py` reads only the first 200,000 rows, so it is not a full-data pipeline. The CSVs in `sample/` can illustrate fields but must not supply production totals. The June 2025 reference archive is not needed for this tool's first version.

## 2. Raw fields and output schema

Read UTF-8 JSON, one object per line. The following paths and types were inspected in the local raw data:

| Raw JSON path | Prepared use |
|---|---|
| `user_id` — integer | Stable account key; do not use the public handle as an identity. |
| `user_name` — string | Optional account display label. |
| `timestamp` — integer Unix seconds | Convert to a timezone-aware UTC timestamp, then derive `playback_day_utc`. |
| `track_metadata.artist_name` — string | Artist label and input to the artist-key rule. |
| `track_metadata.track_name` — string | Track label and input to the track-key rule. |

`listened_at_utc` is a derived field in the samples, not a required raw JSON key. Optional MusicBrainz identifiers must not be required to retain a listen, and this pipeline must not require a reference-table join.

The counts Parquet schema is fixed:

| Column | Type | Definition |
|---|---|---|
| `playback_day_utc` | DATE | Actual playback calendar day in UTC. |
| `artist_key` | UTF-8 string | Canonical artist key under the rule below. |
| `artist_label` | UTF-8 string | Display label determined by that key/mapping. |
| `user_id` | signed 64-bit integer | Positive ListenBrainz account ID. |
| `track_key` | UTF-8 string | Track key scoped to its artist. |
| `track_label` | UTF-8 string | Display title determined by that key/mapping. |
| `play_count` | signed 64-bit integer | Positive number of valid events in the group. |

One row represents one `(playback_day_utc, artist_key, user_id, track_key)` combination. Store each combination once across all output shards. Labels must be consistent for a key. Daily grouping supports whole-day filters; sub-day filtering would require a different prepared contract.

## 3. Cleaning and counting rules

1. Require a JSON object, positive integer `user_id` within the output type's range, representable integer Unix-second `timestamp`, and nonempty string artist/track names after trimming. Reject malformed events with a recorded reason. Do not coerce booleans, fractional timestamps, or numeric strings silently. Missing `user_name` does not reject a valid account.
2. Preserve Unicode names. Apply Unicode NFC normalization and trim leading/trailing whitespace. Preserve case, punctuation, internal spaces, and version labels. Avoid automatic fuzzy matching, accent stripping, or collaboration/remix/live-version merging.
3. Start with all valid artists in the selected dump. Do not silently restrict preparation to artists assumed to belong to Merge Records. A reviewed catalog can later limit interface choices without changing retained data.
4. Keep reviewed artist and track aliases in one versioned mapping file, with identity mapping as the default. Apply mappings consistently to every row, and reject conflicting mapping targets. For unmapped artists, `artist_key` is the normalized artist label. Define `track_key` as the compact JSON serialization of `[artist_key, normalized_track_label]` so equal song titles from different artists stay distinct without delimiter collisions. Mapped targets must follow this same key construction.
5. Use name-based keys consistently in this version, including rows that happen to have MusicBrainz IDs. Mixing ID-based keys on some events with name-based keys on others would split the same artist/track. Reliable-ID matching can be a later versioned preparation change.
6. Every accepted event contributes one play before grouping. Repeated artist/account/track listens are real activity to preserve. Do not deduplicate by day, account, track, or timestamp, or remove imported history. Log suspected duplicates as evidence for a later explicit policy.
7. Invalid required rows are excluded from every downstream metric, including play totals. Report their counts and reasons; the dashboard's coverage note must describe the retained valid events. Use one primary rejection reason per event for reconciliation, plus optional counts of all detected issues.
8. A new run replaces a complete prepared version rather than appending to the previous output. Process each input file once. The initial source is one explicitly selected daily dump; combining additional dumps requires a separate overlap policy.

## 4. Preparation and saved outputs

Implement a local `prepare_data.py` entry point. It receives `--source` (the unpacked dump root) and `--output` (a new prepared-version directory). Locate its `.listens` files recursively and validate the source metadata before processing. Missing files or unsupported schema structure should produce a useful error rather than select a different dump automatically.

Stream and validate raw events in bounded batches, convert only the fields above, and stage accepted rows to disk. Use DuckDB SQL to group by the keys and sum counts; let it spill to a temporary directory instead of accumulating an unbounded Python dictionary. Start with a configurable 1 GB DuckDB memory limit and bounded parsing batches. Check available temporary/output disk space and report failures clearly; measure memory and elapsed time on the actual run.

Write compressed Parquet shards with useful date/artist ordering and row-group statistics. Do not materialize the complete raw or grouped dataset in pandas. Keep the output path contract stable so the loader can query it without knowing staging internals:

```text
prepared/<data_version>/
  counts/part-*.parquet
  artist_index.parquet
  account_index.parquet
  manifest.json
  validation.json
```

- **Artist index:** one row per `artist_key`, with `artist_label`, `first_playback_day_utc`, `last_playback_day_utc`, and `total_plays`. It supports choices and per-artist available-date bounds; date gaps do not imply continuous coverage.
- **Account index:** one row per `user_id`, with a display label. If multiple nonempty handles occur, use the lexicographically smallest normalized handle for deterministic display and record the conflict count. This label is not an account identity or claim about the current handle.
- **Manifest:** source dump name, input file paths relative to the dump and byte sizes, content checksums, submission boundaries, preparation UTC time, preparation/schema/mapping versions, retained playback bounds, output paths, row counts and bytes, and a coverage note. Derive `data_version` from source fingerprints plus schema/preparation/mapping versions so Derek can invalidate caches.
- **Validation report:** raw, accepted, rejected, and prepared row counts; rejection counts; distinct accounts; sum of `play_count`; name-mapping conflicts; source/output sizes; elapsed time and peak memory where measurable. Say explicitly when a measurement is unavailable.

Write into a staging directory and publish the completed version only after validation passes. An interrupted run must not leave output that the app mistakes for a finished dataset. Temporary files can then be removed; keep original downloads intact.

The coding agent should supply the environment requirements and document this invocation (the script is to be built, not already provided):

```text
uv run --with duckdb --with pyarrow python prepare_data.py \
  --source ../dataset_listenbrainz/data/listenbrainz-listens-dump-2661-20260914-000002-incremental \
  --output prepared/<data_version>
```

For later deployment, run the same preparation separately and upload the immutable completed version to storage the loader can query. Do not make dashboard startup download or prepare gigabytes of raw data.

## 5. Build order and done-when checks

Build the field validation/key transformation first, then the streamed staging and SQL aggregation, then indexes/manifest and safe publication. Check a small fixture before running the full source.

The fixture should contain three otherwise identical listens for one account/artist/track/day, one play of a second track by that account, and two plays of the first track by a second account. Expected result: three grouped rows with counts `3`, `1`, and `2`; six total plays and two accounts. This proves repeated listens are counted and aggregation is not mistaken for deduplication.

Also check a UTC-midnight boundary, the same song title under two artists, missing optional identifiers, Unicode names, an invalid timestamp, and a missing required name. Confirm that invalid rows have recorded reasons and that optional metadata does not discard valid activity.

The piece is done when:

- `raw_events = accepted_events + rejected_events`, using mutually exclusive primary rejection reasons.
- `SUM(play_count) = accepted_events`; keys are unique across shards; counts are positive integers; required output fields are non-null.
- Prepared indexes and manifest agree with independent aggregates over counts and their actual files.
- For the checked September 14 dump and the rules above, the measured baseline is 4,375,458 accepted events, zero rejected events, and 21,673 accounts. A mismatch must be explained, not hidden or forced to fit.
- Derek can query the selected artists/days using only the documented output paths and schema; he does not need to parse raw JSON or repeat cleaning logic.
- The manifest contains actual prepared size and the run's measurements; no unmeasured speed or storage claims remain.
