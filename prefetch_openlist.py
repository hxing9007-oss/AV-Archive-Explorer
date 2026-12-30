"""Populate the project-local prefix cache for existing OpenList bindings."""
import argparse
import asyncio
from collections import Counter
from pathlib import Path

from fastapi import HTTPException

from app.database import Database
from app.openlist_video import OpenListVideo,STARTUP_CACHE_BYTES


async def main(data):
    db=Database(data/'library.sqlite3')
    service=OpenListVideo(db)
    with db.connect() as con:
        codes=[row[0] for row in con.execute("""SELECT code FROM openlist_videos
            UNION SELECT code FROM openlist_scan_files WHERE code IS NOT NULL AND available=1 ORDER BY code""")]
    records=[(code,record) for code in codes for record in service.videos(code)]
    counts=Counter()
    print(f'files={len(records)} max_cache_mib={len(records)*STARTUP_CACHE_BYTES//1048576}',flush=True)
    for number,(code,record) in enumerate(records,1):
        try:
            state=await service.startup_files.fetch(code,record)
        except HTTPException as error:
            state=f'http-{error.status_code}'
            counts[state]+=1
            print(f'{number}/{len(records)} {code} {state} {dict(counts)}',flush=True)
            if error.status_code in {401,403,429,503,507}:break
        except Exception as error:
            state=type(error).__name__
            counts[state]+=1
            print(f'{number}/{len(records)} {code} {state} {dict(counts)}',flush=True)
        else:
            counts[state]+=1
            print(f'{number}/{len(records)} {code} {state} {dict(counts)}',flush=True)
            if state=='cached':continue
        await asyncio.sleep(1)
    print(f'Finished this run: {dict(counts)}',flush=True)


if __name__=='__main__':
    root=Path(__file__).resolve().parent
    parser=argparse.ArgumentParser()
    parser.add_argument('--data-dir',type=Path,default=root/'data/library')
    options=parser.parse_args()
    data=options.data_dir.resolve()
    if not data.is_relative_to(root) or not (data/'library.sqlite3').is_file():
        parser.error('Select an existing library inside the project.')
    asyncio.run(main(data))
