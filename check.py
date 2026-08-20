# -*- coding: utf-8 -*-
"""
01_schema.py 를 돌린 뒤, DB가 제대로 만들어졌는지 눈으로 확인하는 스크립트.

실행:  python check.py      (프로젝트 루트에서)
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(errors="replace")

from app.config import DB_PATH

con = sqlite3.connect(DB_PATH)


# ── 1. 어떤 표가 몇 줄씩 만들어졌나 ──────────────────────────
print("=" * 60)
print("1. 만들어진 표")
print("=" * 60)

tables = [r[0] for r in con.execute(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
)]

for t in tables:
    n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"  {t:16s} {n:5d}줄")


# ── 2. 표끼리 연결(외래키)이 잡혔나 ──────────────────────────
print()
print("=" * 60)
print("2. 표끼리 연결된 관계 (외래키)")
print("=" * 60)

for t in tables:
    for row in con.execute(f"PRAGMA foreign_key_list({t})"):
        # row = (id, seq, 참조할표, 이쪽칸, 저쪽칸, ...)
        print(f"  {t}.{row[3]}  →  {row[2]}.{row[4]}")


# ── 3. 실제 데이터 맛보기 ────────────────────────────────────
print()
print("=" * 60)
print("3. 작품 목록 (앞 5개)")
print("=" * 60)

rows = con.execute("""
    SELECT works.work_id, composers.name_ko, works.title_ko, works.catalog_number
    FROM works
    JOIN composers ON composers.composer_id = works.composer_id
    ORDER BY works.work_id
    LIMIT 5
""").fetchall()

for work_id, composer, title, catalog in rows:
    print(f"  {work_id}  {composer} - {title} ({catalog})")


# ── 4. 이 프로젝트의 핵심: 같은 별칭이 여러 작품에 걸리는 경우 ──
print()
print("=" * 60)
print("4. ★ 검색이 반드시 틀리는 지점 (같은 이름, 다른 작품)")
print("=" * 60)

collisions = con.execute("""
    SELECT alias, COUNT(DISTINCT work_id) AS n
    FROM work_aliases
    GROUP BY alias
    HAVING n > 1
    ORDER BY n DESC, alias
""").fetchall()

for alias, n in collisions:
    targets = con.execute("""
        SELECT composers.name_ko, works.title_ko
        FROM work_aliases
        JOIN works     ON works.work_id = work_aliases.work_id
        JOIN composers ON composers.composer_id = works.composer_id
        WHERE work_aliases.alias = ?
    """, (alias,)).fetchall()

    print(f'\n  "{alias}" → {n}개 작품')
    for composer, title in targets:
        print(f"      · {composer} / {title}")


# ── 5. 별칭 통계 ─────────────────────────────────────────────
print()
print("=" * 60)
print("5. 별칭 통계")
print("=" * 60)

total, n_works = con.execute(
    "SELECT COUNT(*), COUNT(DISTINCT work_id) FROM work_aliases"
).fetchone()
print(f"  전체 별칭 {total}개 / 작품 {n_works}개 = 작품당 {total / n_works:.2f}개")

print("\n  언어별")
for lang, n in con.execute(
    "SELECT language, COUNT(*) FROM work_aliases GROUP BY language ORDER BY 2 DESC"
):
    print(f"    {lang:4s} {n:4d}개")

print("\n  유형별")
for kind, n in con.execute(
    "SELECT alias_type, COUNT(*) FROM work_aliases GROUP BY alias_type ORDER BY 2 DESC"
):
    print(f"    {kind:12s} {n:4d}개")

con.close()
print()
print("확인 완료.")
