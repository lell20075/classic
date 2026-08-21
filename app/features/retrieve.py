
import re
import unicodedata

from difflib import SequenceMatcher
from app.db import dicts


# 문자열 정리 함수
def normalize_text(text):
    text = unicodedata.normalize("NFKC", text)
    text = text.lower().strip()
    text = re.sub(r"\s+", " ", text)

    return text


def make_search_key(text):
    text = normalize_text(text)

    # 검색 비교용으로 공백 제거
    text = text.replace(" ", "")

    # 마침표 제거
    text = text.replace(".", "")

    return text

def find_composer(query):
    query_key = make_search_key(query)

    composers = dicts("""
        SELECT
            composer_id,
            name_ko,
            name_en
        FROM composers
    """)

    for composer in composers:
        # 한국어 이름의 마지막 부분
        # "루트비히 판 베토벤" → "베토벤"
        ko_last = composer["name_ko"].split()[-1]

        # 영어 이름의 마지막 부분
        # "Ludwig van Beethoven" → "Beethoven"
        en_last = composer["name_en"].split()[-1]

        if (
            make_search_key(ko_last) in query_key
            or make_search_key(en_last) in query_key
        ):
            return composer["composer_id"]

    return None


# V0: 완전히 똑같은 별칭만 검색
def search_alias_exact(alias):
    return dicts("""
        SELECT
            work_aliases.alias,
            work_aliases.language,
            work_aliases.alias_type,
            works.work_id,
            works.title_ko,
            works.title_en,
            works.catalog_number,
            composers.name_ko AS composer_ko,
            composers.name_en AS composer_en
        FROM work_aliases
        JOIN works
            ON works.work_id = work_aliases.work_id
        JOIN composers
            ON composers.composer_id = works.composer_id
        WHERE work_aliases.alias = ?
    """, (alias,))


# V1: 정규화한 뒤 검색
def search_alias_normalized(query):
    normalized_query = normalize_text(query)

    rows = dicts("""
        SELECT
            work_aliases.alias,
            work_aliases.language,
            work_aliases.alias_type,
            works.work_id,
            works.title_ko,
            works.title_en,
            works.catalog_number,
            composers.name_ko AS composer_ko,
            composers.name_en AS composer_en
        FROM work_aliases
        JOIN works
            ON works.work_id = work_aliases.work_id
        JOIN composers
            ON composers.composer_id = works.composer_id
    """)

    result = []

    for row in rows:
        if normalize_text(row["alias"]) == normalized_query:
            result.append(row)

    return result


def search_alias_compact(query):
    search_key = make_search_key(query)

    rows = dicts("""
        SELECT
            work_aliases.alias,
            work_aliases.language,
            work_aliases.alias_type,
            works.work_id,
            works.title_ko,
            works.title_en,
            works.catalog_number,
            composers.name_ko AS composer_ko,
            composers.name_en AS composer_en
        FROM work_aliases
        JOIN works
            ON works.work_id = work_aliases.work_id
        JOIN composers
            ON composers.composer_id = works.composer_id
    """)

    result = []

    for row in rows:
        if make_search_key(row["alias"]) == search_key:
            result.append(row)

    return result

def search_alias_fuzzy(query, threshold=0.75, limit=5):
    composer_id = find_composer(query)

    query_for_match = query

    if composer_id is not None:
        composer = dicts("""
            SELECT name_ko, name_en
            FROM composers
            WHERE composer_id = ?
        """, (composer_id,))[0]

        names = [
            composer["name_ko"],
            composer["name_ko"].split()[-1],
            composer["name_en"],
            composer["name_en"].split()[-1],
        ]

        for name in names:
            query_for_match = re.sub(
                re.escape(name),
                " ",
                query_for_match,
                flags=re.IGNORECASE,
            )

    query_key = make_search_key(query_for_match)

    rows = dicts("""
        SELECT
            work_aliases.alias,
            work_aliases.language,
            work_aliases.alias_type,
            works.work_id,
            works.title_ko,
            works.title_en,
            works.catalog_number,
            composers.composer_id,
            composers.name_ko AS composer_ko,
            composers.name_en AS composer_en
        FROM work_aliases
        JOIN works
            ON works.work_id = work_aliases.work_id
        JOIN composers
            ON composers.composer_id = works.composer_id
    """)

    results = []

    for row in rows:
        if composer_id is not None:
          if row["composer_id"] != composer_id:
              continue

        alias_key = make_search_key(row["alias"])

        score = SequenceMatcher(
            None,
            query_key,
            alias_key
        ).ratio()

        if score >= threshold:
            row["score"] = score
            results.append(row)

    exact_results = [row for row in results if row["score"] == 1.0]

    if exact_results:
        results = exact_results

    best_by_work = {}

    for row in results:
        work_id = row["work_id"]

        if (
            work_id not in best_by_work
            or row["score"] > best_by_work[work_id]["score"]
        ):
            best_by_work[work_id] = row


    unique_results = list(best_by_work.values())

    unique_results.sort(
        key=lambda x: x["score"],
        reverse=True
    )


    return unique_results[:limit]





def get_work(work_id):
    rows = dicts("""
        SELECT
            works.*,
            composers.name_ko AS composer_ko,
            composers.name_en AS composer_en
        FROM works
        JOIN composers
            ON composers.composer_id = works.composer_id
        WHERE works.work_id = ?
    """, (work_id,))

    return rows[0] if rows else None

if __name__ == "__main__":
    tests = [
    "Op67",
    "베토벤 Op67",
    "스크랴빈 Op67",
    "시벨리우스 Op67",]

    for q in tests:
        print(f"\n검색어: {q}")

        results = search_alias_fuzzy(q)

        if not results:
            print("검색 결과 없음")
            continue

        for row in results:
            print(
                f'{row["score"]:.2f}',
                "/",
                row["alias"],
                f'[{row["alias_type"]}]',
                "→",
                row["composer_ko"],
                row["title_ko"] or row["title_en"],
                row["catalog_number"]
            )