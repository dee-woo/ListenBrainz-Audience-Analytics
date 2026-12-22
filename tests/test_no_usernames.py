"""The published data and the preparation step keep account IDs, never usernames."""
import json
from pathlib import Path

import pyarrow.parquet as pq

from src.prepare_data import prepare
from tests.test_prepare import event

ROOT = Path(__file__).resolve().parents[1]


def test_published_account_index_has_only_ids():
    version = (ROOT / 'prepared/current').read_text(encoding='utf-8').strip()
    for file in (ROOT / 'prepared' / version).rglob('*.parquet'):
        names = pq.read_schema(file).names
        assert not {'user_name', 'display_label'} & set(names), file
    index = pq.read_table(ROOT / 'prepared' / version / 'account_index.parquet')
    assert index.column_names == ['user_id']


def test_preparation_drops_usernames(tmp_path):
    raw = tmp_path / 'raw'
    raw.mkdir()
    record = {**event(), 'user_name': 'private-name-example'}
    (raw / 'x.listens').write_text(json.dumps(record))
    output = tmp_path / 'prepared' / 'v1'
    prepare(raw, output)
    assert pq.read_table(output / 'account_index.parquet').column_names == ['user_id']
    assert not any(b'private-name-example' in p.read_bytes() for p in output.rglob('*') if p.is_file())
