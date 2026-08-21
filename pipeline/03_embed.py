"""글을 벡터로 만들어 넣는다 ― 네 벌이다.

이 파일이 하는 일은 순서를 정하는 것뿐이다. 실제 일은 prep/ 안에서 한다.

🔴 클래식 데이터는 네 종류로 나눠 벡터화한다.
       조각      작품 상세를 나눈 텍스트      -> chunk_vectors
       작품      제목 · 작품번호 · 장르 등    -> work_vectors
       작곡가    이름 · 시대 · 국적 등        -> composer_vectors
       녹음      연주자 · 지휘자 · 음반사 등  -> recording_vectors

🔴 이 파일은 비싸다. 로컬에서 시간이 걸리고 상용 API 를 켜면 그대로 요금이 된다.
   그래서 02_chunk.py 와 갈라 뒀다. 조각을 안 바꿨으면 다시 돌릴 이유가 없다.

앞:    python pipeline/02_chunk.py
실행:  python pipeline/03_embed.py
"""

import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(errors="replace")

from huggingface_hub.utils import disable_progress_bars
from huggingface_hub.utils import logging as hub_logging
from transformers import logging as hf_logging

hf_logging.set_verbosity_error()
hf_logging.disable_progress_bar()
hub_logging.set_verbosity_error()
disable_progress_bars()

from app.core.config import DB_PATH, EMBED_DIM, EMBED_MODEL
from pipeline.prep import embedding, storage

con = sqlite3.connect(DB_PATH)
con.execute("PRAGMA foreign_keys = ON")


# ═══════════════════════════════════════════════ ① 무엇을 벡터로 만드나

def work_text(row):
    """작품 한 줄을 검색용 문장으로. 상세(detail)는 일부러 뺀다."""
    title_ko, title_en, catalog_number, key_signature, genre, form, year, n_movements = row

    title = title_ko or title_en

    return (
        f"{title} · {title_en or ''} · {catalog_number or ''} · "
        f"{key_signature or ''} · {genre or ''} · {form or ''} · "
        f"{year or ''} · {n_movements or ''}악장"
    )


def composer_text(row):
    """작곡가 한 명을 검색용 문장으로 만든다."""
    name_ko, name_en, name_original, birth_year, death_year, era, nationality = row

    name = name_ko or name_en

    return (
        f"{name} · {name_en or ''} · {name_original or ''} · "
        f"{birth_year or ''}-{death_year or ''} · "
        f"{era or ''} · {nationality or ''}"
    )


def recording_text(row):
    """녹음 한 건을 검색용 문장으로 만든다."""
    title_ko, title_en, performer, conductor, year_recorded, label = row

    title = title_ko or title_en

    return (
        f"{title} · {performer or ''} · {conductor or ''} · "
        f"{year_recorded or ''} · {label or ''}"
    )


targets = {}


# ─ 조각 ─ 02_chunk.py 에서 자른 것
r = con.execute("""
    SELECT chunk_id, text
    FROM chunks
    ORDER BY chunk_id
""").fetchall()

targets["chunk"] = (
    "chunk_id",
    "chunks",
    [x[0] for x in r],
    [x[1] for x in r]
)


# ─ 작품 ─
r = con.execute("""
    SELECT
        work_id,
        title_ko,
        title_en,
        catalog_number,
        key_signature,
        genre,
        form,
        year_composed,
        n_movements
    FROM works
    ORDER BY work_id
""").fetchall()

targets["work"] = (
    "work_id",
    "works",
    [x[0] for x in r],
    [work_text(x[1:]) for x in r]
)


# ─ 작곡가 ─
r = con.execute("""
    SELECT
        composer_id,
        name_ko,
        name_en,
        name_original,
        birth_year,
        death_year,
        era,
        nationality
    FROM composers
    ORDER BY composer_id
""").fetchall()

targets["composer"] = (
    "composer_id",
    "composers",
    [x[0] for x in r],
    [composer_text(x[1:]) for x in r]
)


# ─ 녹음 ─ 한 녹음이 한 행이다
r = con.execute("""
    SELECT
        recordings.recording_id,
        works.title_ko,
        works.title_en,
        recordings.performer,
        recordings.conductor,
        recordings.year_recorded,
        recordings.label
    FROM recordings
    JOIN works ON recordings.work_id = works.work_id
    ORDER BY recordings.recording_id
""").fetchall()

targets["recording"] = (
    "recording_id",
    "recordings",
    [x[0] for x in r],
    [recording_text(x[1:]) for x in r]
)


# ═══════════════════════════════════════════════ ② 벡터로 만들어 넣는다

print(f"임베딩 ― {EMBED_MODEL}")

started = time.perf_counter()
embedding.get_embeddings()

print(f"  임베딩기 준비 {time.perf_counter() - started:.1f}초\n")

print(f"  {'무엇':10s} {'개수':>7s} {'평균 글자':>9s} {'걸린 시간':>10s} {'초당':>9s}")

for kind, (key, parent, ids, texts) in targets.items():

    vectors, elapsed = embedding.embed_documents(texts)

    dim = len(vectors[0])

    if dim != EMBED_DIM:
        print(
            f"  경고: config 의 EMBED_DIM({EMBED_DIM}) 과 "
            f"실제 차원({dim}) 이 다르다"
        )

    # 🔴 네 벌 다 같은 코드로 넣는다.
    storage.save_vectors(
        con,
        kind,
        key,
        parent,
        ids,
        vectors,
        dim
    )

    print(
        f"  {kind:10s} {len(ids):>7,} "
        f"{sum(len(t) for t in texts) / len(texts):>9.0f} "
        f"{elapsed:>9.1f}초 "
        f"{len(ids) / elapsed:>8.0f}개"
    )


peek = con.execute("""
    SELECT vector
    FROM work_vectors
    LIMIT 1
""").fetchone()[0]

print(f"\n  실제로 이렇게 들어 있다:\n    {peek[:60]}...")


sample = con.execute("""
    SELECT composer_id
    FROM composer_vectors
    LIMIT 1
""").fetchone()[0]

print(f"\n  작곡가 한 명을 이렇게 적었다 ({sample}):")

print(
    f"    "
    f"{targets['composer'][3][targets['composer'][2].index(sample)]}"
)

con.close()