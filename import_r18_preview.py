"""Stream a PostgreSQL text/COPY dump into a new, isolated preview database.

Source SQL is parsed as data and is never executed. Existing destinations are refused.
"""
from __future__ import annotations
import argparse
import gzip
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT = ROOT / 'r18dotdev_dump_2026-11-10.sql' / 'r18dotdev_dump_2026-11-10.sql'
DEFAULT_OUTPUT = ROOT / 'r18_preview.db'
IDENT = r'(?:"(?:[^"]|"")+"|[A-Za-z_][A-Za-z_0-9$]*)'
QUALIFIED = rf'(?P<table>{IDENT}(?:\.{IDENT})?)'
CREATE = re.compile(rf'^CREATE\s+(?:UNLOGGED\s+)?TABLE\s+{QUALIFIED}\s*\(', re.I)
COPY = re.compile(rf'^COPY\s+{QUALIFIED}\s*\((?P<columns>.*?)\)\s+FROM\s+stdin\s*;\s*$', re.I)
ESCAPES = re.compile(rb'\\(?:[0-7]{1,3}|x[0-9a-fA-F]{1,2}|.)', re.S)
REPLACEMENTS = {b'b': b'\b', b'f': b'\f', b'n': b'\n', b'r': b'\r', b't': b'\t', b'v': b'\v', b'\\': b'\\'}


def identifier(value):
    if value.startswith('"'):
        return value[1:-1].replace('""', '"')
    return value


def table_name(value):
    return identifier(re.findall(IDENT, value)[-1])


def quote(value):
    return '"' + value.replace('"', '""') + '"'


def definitions(value):
    result = []; start = 0; depth = 0; quoted = None; i = 0
    while i < len(value):
        char = value[i]
        if quoted:
            if char == quoted:
                if i + 1 < len(value) and value[i + 1] == quoted:
                    i += 1
                else:
                    quoted = None
        elif char in "\"'": quoted = char
        elif char == '(': depth += 1
        elif char == ')': depth -= 1
        elif char == ',' and depth == 0:
            result.append(value[start:i].strip()); start = i + 1
        i += 1
    result.append(value[start:].strip())
    return result


def parse_create(statement):
    match = CREATE.match(statement.strip())
    if not match or not statement.rstrip().endswith(');'):
        raise ValueError('Unsupported CREATE TABLE syntax')
    name = table_name(match['table']); columns = []
    if name.startswith('__preview_') or name in {'works', 'actors', 'actor_works', 'categories', 'work_categories'}:
        raise ValueError('Source table conflicts with a reserved preview name: ' + name)
    body = statement[statement.index('(') + 1:statement.rfind(')')]
    for definition in definitions(body):
        if not definition or definition.upper().startswith(('CONSTRAINT ', 'PRIMARY KEY ', 'FOREIGN KEY ', 'UNIQUE ', 'CHECK ')):
            continue
        field = re.match(rf'^({IDENT})\s+(.+)$', definition, re.S)
        if not field: raise ValueError('Unrecognized column definition in ' + name)
        column = identifier(field[1]); pg_type = field[2].strip()
        base = pg_type.lower()
        affinity = 'INTEGER' if re.match(r'^(?:smallint|integer|bigint|int[248]?|serial|bigserial|boolean)\b', base) and '[]' not in base else 'TEXT'
        columns.append({'name': column, 'pg_type': pg_type, 'sqlite_type': affinity})
    if not columns or len({c['name'] for c in columns}) != len(columns):
        raise ValueError('Missing or duplicate columns in ' + name)
    return name, columns


def decode_field(raw):
    if raw == b'\\N': return None
    if b'\\' in raw:
        def replace(match):
            token = match[0][1:]
            if token[:1] in b'01234567': return bytes([int(token, 8) & 255])
            if token.startswith(b'x') and len(token) > 1: return bytes([int(token[1:], 16)])
            return REPLACEMENTS.get(token, token)
        raw = ESCAPES.sub(replace, raw)
    return raw.decode('utf-8', errors='strict')


@contextmanager
def source_stream(path):
    with path.open('rb', buffering=8 * 1024 * 1024) as raw:
        if raw.peek(2)[:2] == b'\x1f\x8b':
            with io.BufferedReader(gzip.GzipFile(fileobj=raw), buffer_size=8 * 1024 * 1024) as stream:
                yield stream
        else:
            yield raw


def make_indexes_and_views(con, schemas):
    for table, columns in schemas.items():
        names = {c['name'] for c in columns}
        for field in ('id', 'content_id', 'dvd_id', 'release_date'):
            if field in names:
                con.execute(f'CREATE INDEX {quote("idx_r18_"+table+"_"+field)} ON {quote(table)}({quote(field)})')
        for field in sorted(names):
            if field.endswith('_id') and field not in {'content_id', 'dvd_id', 'id'} and 'content_id' in names:
                con.execute(f'CREATE INDEX {quote("idx_r18_"+table+"_"+field)} ON {quote(table)}({quote(field)},content_id)')
        for field in ('name_kanji', 'name_kana', 'name_romaji', 'name_ja', 'name_en'):
            if field in names:
                con.execute(f'CREATE INDEX {quote("idx_r18_"+table+"_"+field)} ON {quote(table)}({quote(field)} COLLATE NOCASE)')
    required = {'derived_video', 'derived_actress', 'derived_actor', 'derived_video_actress', 'derived_video_actor', 'derived_category', 'derived_video_category'}
    if not required.issubset(schemas):
        raise ValueError('The expected R18 core tables are missing: ' + ', '.join(sorted(required - schemas.keys())))
    con.execute("CREATE INDEX idx_r18_video_code_key ON derived_video(upper(replace(replace(replace(COALESCE(dvd_id,''),'-',''),'_',''),' ','')) COLLATE NOCASE)")
    make_views(con)
    con.commit()


def cover_expression(field):
    if field not in {'jacket_full_url','jacket_thumb_url'}:raise ValueError('Unsupported image column')
    value=f"ltrim({field},'/')"
    return f"CASE WHEN {field} LIKE 'https://%' OR {field} LIKE 'http://%' THEN {field} WHEN ({value} LIKE 'digital/%' OR {value} LIKE 'mono/%') AND instr({value},'..')=0 THEN 'https://pics.dmm.co.jp/'||{value}||CASE WHEN lower({value}) LIKE '%.jpg' OR lower({value}) LIKE '%.jpeg' OR lower({value}) LIKE '%.png' OR lower({value}) LIKE '%.webp' THEN '' ELSE '.jpg' END ELSE NULL END"


def make_views(con):
    for name in ('works','actors','actor_works','categories','work_categories'):con.execute('DROP VIEW IF EXISTS '+quote(name))
    con.execute('CREATE VIEW works AS SELECT rowid AS preview_id,content_id,dvd_id AS code,title_ja,title_en,release_date,runtime_mins AS duration,maker_id,label_id,series_id,jacket_full_url AS cover_source_path,'+cover_expression('jacket_full_url')+' AS cover_url,'+cover_expression('jacket_thumb_url')+' AS thumbnail_url,comment_ja AS summary_ja,comment_en AS summary_en,sample_url,gallery_full_first,gallery_full_last,gallery_thumb_first,gallery_thumb_last,site_id,service_code FROM derived_video')
    con.execute("CREATE VIEW actors AS SELECT 'actress:'||id AS actor_key,id,'actress' AS kind,name_kanji,name_kana,name_romaji,image_url FROM derived_actress UNION ALL SELECT 'actor:'||id,id,'actor',name_kanji,name_kana,NULL,NULL FROM derived_actor")
    con.execute("CREATE VIEW actor_works AS SELECT content_id,'actress:'||actress_id AS actor_key,ordinality,release_date FROM derived_video_actress UNION ALL SELECT content_id,'actor:'||actor_id,ordinality,release_date FROM derived_video_actor")
    con.execute('CREATE VIEW categories AS SELECT * FROM derived_category')
    con.execute('CREATE VIEW work_categories AS SELECT * FROM derived_video_category')
    con.commit()


def import_dump(source, output=DEFAULT_OUTPUT, batch_size=5000):
    if Path(output).resolve()!=DEFAULT_OUTPUT.resolve():
        raise ValueError('Safety guard: the destination must be the project r18_preview.db; other databases are forbidden')
    return import_new_database(source,output,batch_size)


def import_new_database(source, output, batch_size=5000, progress=None, checkpoint=None):
    """Reusable COPY engine; exclusively creates a NEW staging database."""
    source = Path(source).resolve(); output = Path(output).resolve()
    if source.is_dir():
        files = [p for p in source.iterdir() if p.is_file() and p.name.endswith(('.sql', '.sql.gz'))]
        if len(files) != 1: raise ValueError('Choose one unambiguous .sql or .sql.gz file')
        source = files[0]
    if not source.is_file(): raise FileNotFoundError(source)
    if output.exists(): raise FileExistsError('r18_preview.db already exists; it will never be overwritten')
    if not 100 <= batch_size <= 50000: raise ValueError('Batch size must be between 100 and 50000')
    temporary = output.with_name('.r18-preview-import-' + uuid4().hex + '.db')
    started = time.monotonic(); schemas = {}; counts = {}; digest = hashlib.sha256(); line_number = 0
    con = sqlite3.connect(temporary)
    try:
        con.execute('PRAGMA journal_mode=MEMORY'); con.execute('PRAGMA synchronous=OFF')
        con.execute('PRAGMA cache_size=-65536'); con.execute('PRAGMA temp_store=FILE')
        if checkpoint:
            def check_sql_progress():
                checkpoint();return 0
            con.set_progress_handler(check_sql_progress,100000)
        con.execute('CREATE TABLE __preview_schema(table_name TEXT PRIMARY KEY, original_ddl TEXT NOT NULL, columns_json TEXT NOT NULL, row_count INTEGER NOT NULL DEFAULT 0)')
        con.execute('CREATE TABLE __preview_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)'); con.commit()
        with source_stream(source) as stream:
            while raw := stream.readline():
                line_number += 1; digest.update(raw)
                text = raw.decode('utf-8-sig').strip()
                if CREATE.match(text):
                    chunks = [text]
                    while not chunks[-1].rstrip().endswith(');'):
                        extra = stream.readline(); line_number += 1; digest.update(extra)
                        if not extra: raise ValueError('Truncated CREATE TABLE')
                        chunks.append(extra.decode('utf-8').strip())
                        if sum(map(len, chunks)) > 1_000_000: raise ValueError('CREATE TABLE exceeds safety limit')
                    ddl = '\n'.join(chunks); table, columns = parse_create(ddl)
                    if table in schemas: raise ValueError('Duplicate CREATE TABLE: ' + table)
                    schemas[table] = columns; counts[table] = 0
                    con.execute(f'CREATE TABLE {quote(table)} (' + ','.join(quote(c['name'])+' '+c['sqlite_type'] for c in columns) + ')')
                    con.execute('INSERT INTO __preview_schema VALUES(?,?,?,0)', (table, ddl, json.dumps(columns, ensure_ascii=False))); con.commit()
                elif text.upper().startswith('COPY '):
                    match = COPY.match(text)
                    if not match: raise ValueError('Only PostgreSQL text COPY FROM stdin is accepted')
                    table = table_name(match['table'])
                    if table not in schemas: raise ValueError('COPY table has not been declared: ' + table)
                    columns = [identifier(c.strip()) for c in definitions(match['columns'])]
                    by_name = {c['name']: c for c in schemas[table]}
                    if len(set(columns)) != len(columns) or not set(columns).issubset(by_name): raise ValueError('Invalid COPY columns: ' + table)
                    integers = [i for i,c in enumerate(columns) if by_name[c]['sqlite_type'] == 'INTEGER']
                    sql = f'INSERT INTO {quote(table)} (' + ','.join(map(quote, columns)) + ') VALUES (' + ','.join('?' for _ in columns) + ')'
                    batch = []; last_print = time.monotonic()
                    while True:
                        row = stream.readline(); line_number += 1; digest.update(row)
                        if not row: raise ValueError('Truncated COPY data in ' + table)
                        row = row.rstrip(b'\r\n')
                        if row == b'\\.': break
                        parts = row.split(b'\t')
                        if len(parts) != len(columns): raise ValueError(f'{table}: expected {len(columns)} fields, found {len(parts)}')
                        values = [decode_field(p) for p in parts]
                        for i in integers:
                            if values[i] is None: continue
                            value = values[i]
                            values[i] = 1 if value == 't' else 0 if value == 'f' else int(value)
                        batch.append(values)
                        if len(batch) >= batch_size:
                            if checkpoint:checkpoint()
                            con.executemany(sql, batch); con.commit(); counts[table] += len(batch); batch.clear()
                            if progress:progress(table,counts[table],sum(counts.values()))
                            if time.monotonic() - last_print >= 5:
                                print(f'Importing {table}: {counts[table]:,} rows; elapsed {time.monotonic()-started:.1f}s', flush=True); last_print = time.monotonic()
                    if batch: con.executemany(sql, batch); con.commit(); counts[table] += len(batch)
                    con.execute('UPDATE __preview_schema SET row_count=? WHERE table_name=?', (counts[table], table)); con.commit()
                    print(f'Imported {table}: {counts[table]:,} rows', flush=True)
                elif text.upper().startswith(('INSERT INTO ', 'REPLACE INTO ', 'LOAD DATA ')):
                    raise ValueError('Unexpected non-COPY data format; source SQL will not be executed')
                # PostgreSQL SET/ALTER/functions/ownership/psql commands are deliberately not executed.
        print('Building work / actor / category indexes and read-only convenience views…', flush=True)
        if checkpoint:checkpoint()
        if progress:progress('indexes',0,sum(counts.values()))
        make_indexes_and_views(con, schemas)
        for table, count in counts.items():
            actual = con.execute(f'SELECT count(*) FROM {quote(table)}').fetchone()[0]
            if actual != count: raise ValueError('Row-count verification failed for ' + table)
        manifest = {'format': 'PostgreSQL text COPY', 'source': str(source), 'source_bytes': source.stat().st_size,
                    'source_sha256': digest.hexdigest(), 'batch_size': batch_size, 'tables': counts,
                    'imported_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'elapsed_seconds': round(time.monotonic()-started, 2)}
        con.execute('INSERT INTO __preview_metadata VALUES(?,?)', ('manifest', json.dumps(manifest, ensure_ascii=False)))
        con.execute('PRAGMA user_version=1'); con.commit()
        if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok': raise ValueError('SQLite integrity check failed')
        con.execute('PRAGMA optimize'); con.commit(); con.close(); con = None
        # Windows rename refuses an existing destination: no overwrite, including a racing importer.
        if output.exists(): raise FileExistsError(output)
        temporary.rename(output)
        print(json.dumps({'database': str(output), 'table_rows': counts, 'total_rows': sum(counts.values()),
                          'elapsed_seconds': round(time.monotonic()-started, 2), 'database_bytes': output.stat().st_size}, ensure_ascii=False, indent=2), flush=True)
        return manifest
    except BaseException as error:
        if con is not None: con.close()
        if temporary.parent == output.parent and temporary.name.startswith('.r18-preview-import-'):
            temporary.unlink(missing_ok=True)
        raise RuntimeError(f'Import failed near source line {line_number}; production databases untouched: {error}') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', nargs='?', type=Path, default=DEFAULT_INPUT)
    parser.add_argument('--batch-size', type=int, default=5000)
    args = parser.parse_args()
    try: import_dump(args.source, batch_size=args.batch_size)
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr); return 1
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
