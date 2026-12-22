"""Publish a new prepared version after cleaning artist encoding in an existing one.

The original incremental dump is not distributed with the team repository. Its
prepared counts retain the day, artist, account, track, and weighted play count
needed for this identity correction. Run from the repository root:

    uv run python -m scripts.normalize_prepared_artists prepared/20261019-v1 prepared/20261019-v2
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import uuid

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from src.prepare_data import artist_label


def publish(source, output):
    source, output = Path(source), Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError('Output version already exists')
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = output.parent / ('.staging-' + uuid.uuid4().hex)
    stage.mkdir()
    (stage / 'counts').mkdir()
    try:
        with duckdb.connect() as con:
            original_index = con.execute(
                'SELECT artist_key FROM read_parquet(?)',
                [str(source / 'artist_index.parquet')],
            ).fetchall()
            mapping = pa.table({
                'original': [key for (key,) in original_index],
                'canonical': [artist_label(key) for (key,) in original_index],
            })
            pq.write_table(mapping, stage / 'artist_mapping.parquet')
            con.execute('SET memory_limit=\'1GB\'')
            con.execute('SET threads=2')
            con.execute(
                """COPY (
                    WITH canonical AS (
                        SELECT c.playback_day_utc, m.canonical AS artist_key,
                               m.canonical AS artist_label, c.user_id,
                               to_json([m.canonical, c.track_label])::VARCHAR AS track_key,
                               c.track_label, c.play_count
                        FROM read_parquet(?) c
                        JOIN read_parquet(?) m ON c.artist_key = m.original
                    )
                    SELECT playback_day_utc, artist_key, artist_label, user_id,
                           track_key, track_label, sum(play_count)::BIGINT AS play_count
                    FROM canonical GROUP BY ALL ORDER BY artist_key, playback_day_utc
                ) TO ? (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 32768)""",
                [str(source / 'counts' / '*.parquet'),
                 str(stage / 'artist_mapping.parquet'),
                 str(stage / 'counts' / 'part-000.parquet')],
            )
            con.execute(
                """COPY (
                    SELECT artist_key, min(artist_label) AS artist_label,
                           min(playback_day_utc) AS first_day_utc,
                           max(playback_day_utc) AS last_day_utc,
                           sum(play_count)::BIGINT AS total_plays
                    FROM read_parquet(?) GROUP BY artist_key ORDER BY artist_key
                ) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)""",
                [str(stage / 'counts' / '*.parquet'),
                 str(stage / 'artist_index.parquet')],
            )
            rows, plays, users, first, last = con.execute(
                'SELECT count(*), sum(play_count), count(DISTINCT user_id), '
                'min(playback_day_utc), max(playback_day_utc) FROM read_parquet(?)',
                [str(stage / 'counts' / '*.parquet')],
            ).fetchone()
            index_plays = con.execute(
                'SELECT sum(total_plays) FROM read_parquet(?)',
                [str(stage / 'artist_index.parquet')],
            ).fetchone()[0]
            if (plays != manifest['accepted_events'] or index_plays != plays
                    or users != manifest['distinct_accounts']
                    or str(first) != manifest['first_day_utc']
                    or str(last) != manifest['last_day_utc']):
                raise ValueError('Prepared identity reconciliation failed')

        shutil.copy2(source / 'account_index.parquet', stage / 'account_index.parquet')
        (stage / 'artist_mapping.parquet').unlink()
        report = {
            'raw_events': manifest['raw_events'],
            'accepted_events': manifest['accepted_events'],
            'rejected_events': manifest['rejected_events'],
            'rejection_reasons': manifest['rejection_reasons'],
            'grouped_rows': rows,
            'distinct_accounts': users,
            'validation_passed': True,
        }
        updated = {
            **manifest, **report, 'version': output.name,
            'preparation_version': 2,
            'mapping_version': 'artist-encoding-v2',
            'derived_from_prepared_version': manifest['version'],
        }
        updated['prepared_bytes'] = sum(p.stat().st_size for p in stage.rglob('*.parquet'))
        (stage / 'validation.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        (stage / 'manifest.json').write_text(json.dumps(updated, indent=2) + '\n', encoding='utf-8')
        stage.rename(output)
        pointer = output.parent / ('.current-' + uuid.uuid4().hex)
        pointer.write_text(output.name + '\n', encoding='utf-8')
        os.replace(pointer, output.parent / 'current')
        return updated
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('output')
    args = parser.parse_args()
    result = publish(args.source, args.output)
    print(json.dumps({k: result[k] for k in (
        'version', 'derived_from_prepared_version', 'accepted_events',
        'grouped_rows', 'distinct_accounts', 'prepared_bytes')}, indent=2))
