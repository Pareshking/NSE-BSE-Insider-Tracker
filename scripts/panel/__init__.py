"""One auditor's read-only questions to the stored tables (owner, 29 Dec 2026: a panel of experts audits the data). `PANEL:role` in Clean peek runs
scripts/panel/<role>.py: `run(read, keys)`, where `read(key)` gives a table and `keys(prefix)` lists what is stored. Neither can write."""
from __future__ import annotations

import importlib
import io

import pandas as pd


def main(r2, role: str) -> None:
    import clean_writer as cw
    seen: dict = {}

    def read(key: str) -> pd.DataFrame | None:
        if key not in seen:
            body = cw.get(r2, key)
            seen[key] = pd.read_parquet(io.BytesIO(body)) if body else None
        return seen[key]

    def keys(prefix: str) -> list[str]:
        import os
        out, more = [], {}
        while True:
            page = r2.list_objects_v2(Bucket=os.environ['R2_BUCKET_NAME'], Prefix=prefix, **more)
            out += [o['Key'] for o in page.get('Contents', [])]
            if not page.get('IsTruncated'):
                return out
            more = {'ContinuationToken': page['NextContinuationToken']}

    pd.set_option('display.width', 220, 'display.max_columns', 40, 'display.max_rows', 200, 'display.max_colwidth', 40)
    importlib.import_module(f'panel.{role}').run(read, keys)
