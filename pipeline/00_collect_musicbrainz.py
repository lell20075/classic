from __future__ import annotations

"""
MusicBrainz에서 클래식 작품/별칭 데이터를 수집해
현재 classic-ai 프로젝트의 CSV 구조에 맞춰 저장하는 스크립트.

기본 동작:
- 기존 data/composers.csv, works.csv, work_aliases.csv는 건드리지 않음
- 기존 데이터를 읽어서 보존한 채 새 작품을 추가한 결과를
  data/generated/ 아래에 저장
- MusicBrainz API 응답은 data/generated/_cache/에 캐시
- 기본값은 "새 작품 500개 추가" 목표
- 검색 프로젝트의 핵심인 composers / works / work_aliases만 생성

실행:
    python -m pipeline.00_collect_musicbrainz

새 작품 수 변경:
    python -m pipeline.00_collect_musicbrainz --target-new 100

생성 결과를 실제 data/*.csv에 적용(원본은 backup 폴더에 백업):
    python -m pipeline.00_collect_musicbrainz --target-new 500 --apply
"""

import argparse
import csv
import hashlib
import json
import re
import shutil
import sqlite3
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


# ---------------------------------------------------------------------
# 0. 경로 / API 기본 설정
# ---------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = DATA_DIR / "generated"
CACHE_DIR = OUT_DIR / "_cache"

MB_BASE = "https://musicbrainz.org/ws/2"

# MusicBrainz는 의미 있는 User-Agent를 요구하고,
# 초당 1회보다 빠르게 호출하면 안 된다.
USER_AGENT = "ClassicAIEntitySearch/0.1 (educational portfolio project)"
REQUEST_INTERVAL = 1.1

PAGE_SIZE = 100
MAX_PAGES_PER_COMPOSER = 3

_last_request_at = 0.0


# ---------------------------------------------------------------------
# 1. 수집 대상 작곡가
# ---------------------------------------------------------------------
# 한 작곡가에게 데이터가 지나치게 몰리지 않도록 여러 작곡가를 섞는다.
# MusicBrainz에서 이 이름으로 작곡가를 검색한 뒤 Person 타입 중 최상위 결과를 사용한다.

TARGET_COMPOSERS = [
    "Johann Sebastian Bach",
    "George Frideric Handel",
    "Antonio Vivaldi",
    "Domenico Scarlatti",
    "Joseph Haydn",
    "Wolfgang Amadeus Mozart",
    "Ludwig van Beethoven",
    "Franz Schubert",
    "Felix Mendelssohn",
    "Frédéric Chopin",
    "Robert Schumann",
    "Franz Liszt",
    "Johannes Brahms",
    "Pyotr Ilyich Tchaikovsky",
    "Antonín Dvořák",
    "Edvard Grieg",
    "Camille Saint-Saëns",
    "César Franck",
    "Gabriel Fauré",
    "Claude Debussy",
    "Maurice Ravel",
    "Gustav Mahler",
    "Richard Strauss",
    "Sergei Rachmaninoff",
    "Alexander Scriabin",
    "Jean Sibelius",
    "Edward Elgar",
    "Giuseppe Verdi",
    "Giacomo Puccini",
    "Richard Wagner",
    "Modest Mussorgsky",
    "Nikolai Rimsky-Korsakov",
    "Sergei Prokofiev",
    "Igor Stravinsky",
    "Dmitri Shostakovich",
    "Béla Bartók",
    "Bedřich Smetana",
    "Georges Bizet",
    "Alexander Borodin",
    "George Gershwin",
]


# 작품 type이 아래 목록에 들어오면 검색 데이터셋에 우선적으로 채택한다.
# MusicBrainz에서 type 표기가 없는 작품도 있으므로 "필수 조건"은 아니다.

COMPOSER_NAME_KO = {
    "Johann Sebastian Bach": "요한 제바스티안 바흐",
    "George Frideric Handel": "게오르크 프리드리히 헨델",
    "Antonio Vivaldi": "안토니오 비발디",
    "Domenico Scarlatti": "도메니코 스카를라티",
    "Joseph Haydn": "요제프 하이든",
    "Wolfgang Amadeus Mozart": "볼프강 아마데우스 모차르트",
    "Ludwig van Beethoven": "루트비히 판 베토벤",
    "Franz Schubert": "프란츠 슈베르트",
    "Felix Mendelssohn": "펠릭스 멘델스존",
    "Frédéric Chopin": "프레데리크 쇼팽",
    "Robert Schumann": "로베르트 슈만",
    "Franz Liszt": "프란츠 리스트",
    "Johannes Brahms": "요하네스 브람스",
    "Pyotr Ilyich Tchaikovsky": "표트르 일리치 차이콥스키",
    "Antonín Dvořák": "안토닌 드보르자크",
    "Edvard Grieg": "에드바르 그리그",
    "Camille Saint-Saëns": "카미유 생상스",
    "César Franck": "세자르 프랑크",
    "Gabriel Fauré": "가브리엘 포레",
    "Claude Debussy": "클로드 드뷔시",
    "Maurice Ravel": "모리스 라벨",
    "Gustav Mahler": "구스타프 말러",
    "Richard Strauss": "리하르트 슈트라우스",
    "Sergei Rachmaninoff": "세르게이 라흐마니노프",
    "Alexander Scriabin": "알렉산드르 스크랴빈",
    "Jean Sibelius": "장 시벨리우스",
    "Edward Elgar": "에드워드 엘가",
    "Giuseppe Verdi": "주세페 베르디",
    "Giacomo Puccini": "자코모 푸치니",
    "Richard Wagner": "리하르트 바그너",
    "Modest Mussorgsky": "모데스트 무소륵스키",
    "Nikolai Rimsky-Korsakov": "니콜라이 림스키코르사코프",
    "Sergei Prokofiev": "세르게이 프로코피예프",
    "Igor Stravinsky": "이고르 스트라빈스키",
    "Dmitri Shostakovich": "드미트리 쇼스타코비치",
    "Béla Bartók": "벨라 바르톡",
    "Bedřich Smetana": "베드르지흐 스메타나",
    "Georges Bizet": "조르주 비제",
    "Alexander Borodin": "알렉산드르 보로딘",
    "George Gershwin": "조지 거슈윈",
}


PREFERRED_WORK_TYPES = {
    "Symphony",
    "Concerto",
    "Sonata",
    "Suite",
    "Ballet",
    "Opera",
    "Overture",
    "Tone poem",
    "Symphonic poem",
    "Chamber music",
    "Mass",
    "Cantata",
    "Oratorio",
    "Aria",
    "Song",
}

TYPE_TO_KO = {
    "Symphony": "교향곡",
    "Concerto": "협주곡",
    "Sonata": "소나타",
    "Suite": "모음곡",
    "Ballet": "발레",
    "Opera": "오페라",
    "Overture": "서곡",
    "Tone poem": "교향시",
    "Symphonic poem": "교향시",
    "Chamber music": "실내악",
    "Mass": "미사",
    "Cantata": "칸타타",
    "Oratorio": "오라토리오",
    "Aria": "아리아",
    "Song": "가곡",
}


# ---------------------------------------------------------------------
# 2. CSV 유틸
# ---------------------------------------------------------------------

COMPOSER_COLUMNS = [
    "composer_id",
    "name_ko",
    "name_en",
    "name_original",
    "birth_year",
    "death_year",
    "era",
    "nationality",
]

WORK_COLUMNS = [
    "work_id",
    "composer_id",
    "title_ko",
    "title_en",
    "catalog_number",
    "key_signature",
    "genre",
    "form",
    "year_composed",
    "n_movements",
]

ALIAS_COLUMNS = [
    "alias_id",
    "work_id",
    "alias",
    "language",
    "alias_type",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()

        for row in rows:
            writer.writerow({col: row.get(col, "") for col in columns})


def next_number(rows: list[dict[str, str]], column: str, prefix: str) -> int:
    numbers = []

    for row in rows:
        value = row.get(column, "")
        m = re.fullmatch(rf"{re.escape(prefix)}(\d+)", value)

        if m:
            numbers.append(int(m.group(1)))

    return max(numbers, default=0) + 1


def make_id(prefix: str, number: int, width: int) -> str:
    return f"{prefix}{number:0{width}d}"


# ---------------------------------------------------------------------
# 3. 문자열 정규화 / 중복 확인용
# ---------------------------------------------------------------------

def normalize(text: str | None) -> str:
    if not text:
        return ""

    text = unicodedata.normalize("NFKC", text)
    text = text.casefold()
    text = re.sub(r"[\s\.\,\-_:;'\"’“”()\[\]{}]+", "", text)

    return text


def language_code(locale: str | None) -> str:
    if not locale:
        return "und"

    return locale.split("_")[0].split("-")[0].lower()


# ---------------------------------------------------------------------
# 4. MusicBrainz API
# ---------------------------------------------------------------------

def cache_path_for(url: str) -> Path:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{digest}.json"


def wait_for_rate_limit() -> None:
    global _last_request_at

    elapsed = time.monotonic() - _last_request_at

    if elapsed < REQUEST_INTERVAL:
        time.sleep(REQUEST_INTERVAL - elapsed)


def mb_get(endpoint: str, params: dict[str, object], retries: int = 4) -> dict:
    """
    MusicBrainz GET 요청.
    같은 URL의 결과가 캐시에 있으면 네트워크 요청 없이 캐시를 사용한다.
    """

    global _last_request_at

    params = dict(params)
    params["fmt"] = "json"

    query = urlencode(params)
    url = f"{MB_BASE}/{endpoint}?{query}"

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = cache_path_for(url)

    if cached.exists():
        with cached.open("r", encoding="utf-8") as f:
            return json.load(f)

    for attempt in range(1, retries + 1):
        try:
            wait_for_rate_limit()

            request = Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                },
            )

            with urlopen(request, timeout=30) as response:
                data = json.load(response)

            _last_request_at = time.monotonic()

            with cached.open("w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            return data

        except HTTPError as e:
            _last_request_at = time.monotonic()

            # 일시적 서버 오류나 rate limit이면 조금 뒤 재시도
            if e.code in {429, 500, 502, 503, 504} and attempt < retries:
                time.sleep(2 * attempt)
                continue

            raise RuntimeError(f"MusicBrainz HTTP 오류: {e.code} / {url}") from e

        except (URLError, TimeoutError) as e:
            _last_request_at = time.monotonic()

            if attempt < retries:
                time.sleep(2 * attempt)
                continue

            raise RuntimeError(f"MusicBrainz 연결 오류: {url}") from e

    raise RuntimeError(f"MusicBrainz 요청 실패: {url}")


# 검색 이름이 대표 표기와 달라도 놓치지 않기 위한 fallback.
# 현재 TARGET_COMPOSERS 중 특히 표기 차이가 자주 나는 작곡가는
# MusicBrainz의 고정 MBID를 마지막 안전장치로 사용한다.
KNOWN_ARTIST_MBIDS = {
    "Frédéric Chopin": "09ff1fe8-d61c-4b98-bb82-18487c74d7b7",
}


def lookup_artist_by_mbid(mbid: str) -> dict | None:
    try:
        return mb_get(
            f"artist/{mbid}",
            {
                "inc": "aliases",
            },
        )
    except Exception:
        return None


def find_artist(name: str) -> dict | None:
    """
    작곡가 이름으로 MusicBrainz Artist를 찾는다.

    순서:
    1. artist 필드 검색
    2. alias 필드 검색
    3. 필드 제한 없는 전체 검색
    4. 그래도 실패하면 KNOWN_ARTIST_MBIDS fallback

    예:
    Frédéric Chopin은 MusicBrainz의 대표 이름이 Fryderyk Chopin이라
    artist:"Frédéric Chopin"만 검색하면 놓칠 수 있다.
    """

    queries = [
        f'artist:"{name}"',
        f'alias:"{name}"',
        f'"{name}"',
    ]

    for query_text in queries:
        data = mb_get(
            "artist",
            {
                "query": query_text,
                "limit": 10,
            },
        )

        artists = data.get("artists", [])

        persons = [
            artist
            for artist in artists
            if artist.get("type") == "Person"
        ]

        candidates = persons or artists

        if not candidates:
            continue

        # 검색 점수 높은 순
        candidates.sort(
            key=lambda x: int(x.get("score", 0)),
            reverse=True,
        )

        # 너무 엉뚱한 동명이인 방지:
        # 최고 점수가 70 미만이면 다음 검색 방식도 시도한다.
        best = candidates[0]
        best_score = int(best.get("score", 0))

        if best_score >= 70:
            return best

    # 마지막 안전장치: 알려진 MBID 직접 조회
    fallback_mbid = KNOWN_ARTIST_MBIDS.get(name)

    if fallback_mbid:
        artist = lookup_artist_by_mbid(fallback_mbid)

        if artist:
            return artist

    return None


def work_is_composed_by(work: dict, artist_mbid: str) -> bool:
    """
    browse 결과에는 composer 외의 관계로 연결된 work도 들어올 수 있으므로
    artist-rels 중 type=composer인 관계만 인정한다.
    """

    relations = work.get("relations", [])

    for rel in relations:
        if rel.get("type") != "composer":
            continue

        artist = rel.get("artist") or {}

        if artist.get("id") == artist_mbid:
            return True

    return False


def browse_composed_works(
    artist_mbid: str,
    wanted_candidates: int,
) -> list[dict]:
    """
    한 작곡가와 연결된 work를 최대 MAX_PAGES_PER_COMPOSER 페이지까지 가져온다.
    """

    collected = []

    for page in range(MAX_PAGES_PER_COMPOSER):
        offset = page * PAGE_SIZE

        data = mb_get(
            "work",
            {
                "artist": artist_mbid,
                "limit": PAGE_SIZE,
                "offset": offset,
                "inc": "aliases+artist-rels+work-rels",
            },
        )

        works = data.get("works", [])

        for work in works:
            if work_is_composed_by(work, artist_mbid):
                collected.append(work)

        if len(collected) >= wanted_candidates:
            break

        if len(works) < PAGE_SIZE:
            break

    return collected


# ---------------------------------------------------------------------
# 5. MusicBrainz 데이터를 현재 CSV 컬럼으로 변환
# ---------------------------------------------------------------------

CATALOG_PATTERNS = [
    # Op. 67 / Op 23 No. 5
    r"\bOp\.?\s*\d+(?:\s*(?:No\.?|Nr\.?)\s*\d+)?[a-z]?\b",
    # BWV 1007
    r"\bBWV\s*\d+[a-z]?\b",
    # K. 331 / KV 331
    r"\bK(?:V)?\.?\s*\d+[a-z]?\b",
    # D. 759
    r"\bD\.?\s*\d+[a-z]?\b",
    # RV 269
    r"\bRV\s*\d+[a-z]?\b",
    # S. 141
    r"\bS\.?\s*\d+[a-z]?\b",
    # Hob. I:104
    r"\bHob\.?\s*[A-Za-z0-9]+[:/]\s*\d+[a-z]?\b",
    # WoO 59
    r"\bWoO\s*\d+[a-z]?\b",
]

MOVEMENT_WORDS = re.compile(
    r"\b("
    r"allegro|adagio|andante|scherzo|finale|menuetto|"
    r"minuetto|largo|presto|vivace|lento|moderato|"
    r"allegretto|adagietto"
    r")\b",
    re.IGNORECASE,
)


def all_alias_strings(work: dict) -> list[str]:
    values = [work.get("title", "")]

    for alias in work.get("aliases", []):
        name = alias.get("name", "")

        if name:
            values.append(name)

    return [v for v in values if v]


def extract_catalog_number(work: dict) -> str:
    texts = all_alias_strings(work)

    for text in texts:
        for pattern in CATALOG_PATTERNS:
            m = re.search(pattern, text, re.IGNORECASE)

            if m:
                value = re.sub(r"\s+", " ", m.group(0)).strip()
                return value

    return ""


def choose_alias_by_locale(work: dict, locale: str) -> str:
    aliases = work.get("aliases", [])

    matches = [
        alias
        for alias in aliases
        if language_code(alias.get("locale")) == locale
        and alias.get("name")
    ]

    if not matches:
        return ""

    # primary alias가 있으면 우선
    matches.sort(
        key=lambda x: bool(x.get("primary")),
        reverse=True,
    )

    return matches[0]["name"]


def structural_part_status(work: dict) -> str:
    """
    MusicBrainz work-work 'parts' 관계를 이용해 작품의 계층을 판별한다.

    반환값:
    - "top_level": 상위 작품 또는 parts 부모 관계가 없음
    - "collection_piece": 모음집의 일부지만 독립적으로 연주되는 작품
      (예: 연습곡집/전주곡집 속 개별곡)
    - "structural_part": 악장, 막, 오페라 번호 등 상위 작품의 구조적 구성요소

    MusicBrainz의 'parts' 관계에서 현재 work가 자식이면 direction이
    backward(= part of)로 오는 것을 기준으로 처리한다.
    """

    for rel in work.get("relations", []):
        if rel.get("target-type") != "work":
            continue

        if rel.get("type") != "parts":
            continue

        # forward는 "이 작품이 다른 작품을 parts로 가진다"는 부모 방향.
        # 우리가 제외하려는 것은 현재 작품이 다른 작품의 part인 경우다.
        if rel.get("direction") != "backward":
            continue

        attrs = {
            str(attr).strip().lower()
            for attr in rel.get("attributes", [])
        }

        # MusicBrainz의 part of collection은
        # "묶음 전체를 한 작품처럼 연주하는 것이 아니라,
        # 개별 곡이 독립적으로 연주될 수 있는 컬렉션"을 뜻한다.
        if "part of collection" in attrs:
            return "collection_piece"

        # movement / act / number 속성이 있거나,
        # 별도 속성 없이 단순히 상위 작품의 part라면
        # 현재 1차 엔티티 검색 데이터셋에서는 구조적 하위 작품으로 본다.
        return "structural_part"

    return "top_level"


def looks_like_movement(work: dict) -> bool:
    """
    완벽한 악장 판별기가 아니라, 1차 자동 수집에서
    명백한 악장/부분 작품이 너무 많이 섞이는 것을 줄이는 휴리스틱.
    """

    title = work.get("title", "").strip()

    if not title:
        return True

    # "I. Allegro", "III: Adagio" 같은 형태
    if re.match(r"^(?:[IVXLC]+|\d+)\s*[\.\:\-]\s*", title, re.IGNORECASE):
        return True

    # type이 없고 제목이 단순 템포 지시어 중심이면 악장일 가능성이 높음
    if not work.get("type") and MOVEMENT_WORDS.search(title):
        return True

    return False


def candidate_score(work: dict) -> float:
    """
    MusicBrainz에는 '클래식 명곡 인기순' 같은 점수가 없으므로,
    엔티티 검색 실험에 정보가 풍부한 작품을 우선 선택하기 위한 점수.
    """

    score = 0.0
    work_type = work.get("type")

    if work_type in PREFERRED_WORK_TYPES:
        score += 3.0

    aliases = work.get("aliases", [])
    score += min(len(aliases), 5) * 0.6

    if extract_catalog_number(work):
        score += 2.0

    if choose_alias_by_locale(work, "en"):
        score += 0.8

    if choose_alias_by_locale(work, "ko"):
        score += 1.2

    part_status = structural_part_status(work)

    if part_status == "structural_part":
        score -= 20.0

    if looks_like_movement(work):
        score -= 5.0

    return score


def classify_alias(alias: dict, canonical_title: str) -> str:
    name = alias.get("name", "")
    alias_type = alias.get("type") or ""

    if normalize(name) == normalize(canonical_title):
        return "canonical"

    if any(re.search(pattern, name, re.IGNORECASE) for pattern in CATALOG_PATTERNS):
        return "catalog"

    if alias_type:
        return alias_type.lower().replace(" ", "_")

    return "translation" if alias.get("locale") else "alias"


def build_work_alias_rows(
    work_id: str,
    work: dict,
    composer_search_name: str,
    alias_counter: int,
) -> tuple[list[dict[str, str]], int]:
    """
    MusicBrainz alias + 검색에 도움이 되는 안전한 자동 별칭을 만든다.
    한국식 약칭(베5, 라흐2 등)은 여기서 억지로 생성하지 않는다.
    """

    rows = []
    seen = set()

    canonical_title = work.get("title", "").strip()
    catalog_number = extract_catalog_number(work)

    def add(alias: str, language: str, alias_type: str) -> None:
        nonlocal alias_counter

        alias = alias.strip()

        if not alias:
            return

        key = normalize(alias)

        if not key or key in seen:
            return

        seen.add(key)

        rows.append(
            {
                "alias_id": make_id("A", alias_counter, 4),
                "work_id": work_id,
                "alias": alias,
                "language": language,
                "alias_type": alias_type,
            }
        )

        alias_counter += 1

    # MusicBrainz canonical title
    add(canonical_title, work.get("language") or "und", "canonical")

    # MusicBrainz alias
    for alias in work.get("aliases", []):
        add(
            alias.get("name", ""),
            language_code(alias.get("locale")),
            classify_alias(alias, canonical_title),
        )

    # 작품번호만 따로 검색하는 경우를 위해 catalog alias 추가
    if catalog_number:
        add(catalog_number, "und", "catalog")

    # "Beethoven Symphony No. 5" 같은 검색을 돕는 자동 별칭
    if composer_search_name and canonical_title:
        add(
            f"{composer_search_name} {canonical_title}",
            "en",
            "generated",
        )

    if composer_search_name and catalog_number:
        surname = composer_search_name.split()[-1]
        add(
            f"{surname} {catalog_number}",
            "en",
            "generated",
        )

    return rows, alias_counter


# ---------------------------------------------------------------------
# 6. 기존 데이터 중복 방지용 인덱스
# ---------------------------------------------------------------------

def build_existing_indexes(
    composers: list[dict[str, str]],
    works: list[dict[str, str]],
    aliases: list[dict[str, str]],
):
    composer_by_name: dict[str, dict[str, str]] = {}

    for composer in composers:
        for field in ("name_ko", "name_en", "name_original"):
            key = normalize(composer.get(field))

            if key:
                composer_by_name[key] = composer

    work_by_id = {
        row["work_id"]: row
        for row in works
    }

    keys_by_composer: dict[str, set[str]] = {}

    for work in works:
        composer_id = work["composer_id"]
        bucket = keys_by_composer.setdefault(composer_id, set())

        for field in ("title_ko", "title_en", "catalog_number"):
            key = normalize(work.get(field))

            if key:
                bucket.add(key)

    for alias in aliases:
        work = work_by_id.get(alias["work_id"])

        if not work:
            continue

        bucket = keys_by_composer.setdefault(work["composer_id"], set())
        key = normalize(alias.get("alias"))

        if key:
            bucket.add(key)

    return composer_by_name, keys_by_composer


def candidate_keys(work: dict) -> set[str]:
    keys = set()

    for text in all_alias_strings(work):
        key = normalize(text)

        if key:
            keys.add(key)

    catalog = normalize(extract_catalog_number(work))

    if catalog:
        keys.add(catalog)

    return keys


# ---------------------------------------------------------------------
# 7. 실제 수집
# ---------------------------------------------------------------------

def collect(target_new: int, per_composer: int) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    composers = read_csv(DATA_DIR / "composers.csv")
    works = read_csv(DATA_DIR / "works.csv")
    aliases = read_csv(DATA_DIR / "work_aliases.csv")

    composer_by_name, keys_by_composer = build_existing_indexes(
        composers,
        works,
        aliases,
    )

    composer_counter = next_number(composers, "composer_id", "CP")
    work_counter = next_number(works, "work_id", "W")
    alias_counter = next_number(aliases, "alias_id", "A")

    source_mapping = []

    added_works = 0
    skipped_duplicates = 0
    skipped_movements = 0
    failed_composers = []

    print(f"기존 작품: {len(works)}개")
    print(f"새 작품 목표: {target_new}개")
    print()

    for search_name in TARGET_COMPOSERS:
        if added_works >= target_new:
            break

        print(f"[작곡가] {search_name}")

        artist = find_artist(search_name)

        if not artist:
            print("  - MusicBrainz 작곡가 검색 실패")
            failed_composers.append(search_name)
            continue

        artist_mbid = artist["id"]
        artist_name = artist.get("name", search_name)

        print(f"  - MusicBrainz: {artist_name} / {artist_mbid}")

        # 기존 작곡가와 이름이 같으면 기존 composer_id 재사용
        existing_composer = None

        for possible_name in (
            search_name,
            artist_name,
            artist.get("sort-name", ""),
        ):
            key = normalize(possible_name)

            if key in composer_by_name:
                existing_composer = composer_by_name[key]
                break

        if existing_composer:
            composer_id = existing_composer["composer_id"]
        else:
            composer_id = make_id("CP", composer_counter, 2)
            composer_counter += 1

            life_span = artist.get("life-span") or {}

            new_composer = {
                "composer_id": composer_id,

                # 수집 대상 작곡가는 한국어 표기를 함께 저장한다.
                "name_ko": COMPOSER_NAME_KO.get(search_name, ""),
                "name_en": search_name,
                "name_original": artist_name,
                "birth_year": (life_span.get("begin") or "")[:4],
                "death_year": (life_span.get("end") or "")[:4],
                "era": "",
                "nationality": "",
            }

            composers.append(new_composer)

            for value in (
                new_composer["name_ko"],
                new_composer["name_en"],
                new_composer["name_original"],
            ):
                key = normalize(value)

                if key:
                    composer_by_name[key] = new_composer

        # 한 작곡가에게 너무 많은 작품이 몰리지 않게 후보를 넉넉히 받고
        # 정보량이 많은 작품부터 고른다.
        raw_candidates = browse_composed_works(
            artist_mbid,
            wanted_candidates=max(per_composer * 4, 50),
        )

        raw_candidates.sort(
            key=candidate_score,
            reverse=True,
        )

        added_for_composer = 0
        composer_keys = keys_by_composer.setdefault(composer_id, set())

        for work in raw_candidates:
            if added_works >= target_new:
                break

            if added_for_composer >= per_composer:
                break

            part_status = structural_part_status(work)

            if part_status == "structural_part":
                skipped_movements += 1
                continue

            # relation 정보가 없는 데이터 중 제목만 봐도 명백한 악장처럼 보이는 경우도 제외.
            # 단, collection_piece는 독립 검색 대상이므로 제목 휴리스틱보다 우선해 유지한다.
            if part_status != "collection_piece" and looks_like_movement(work):
                skipped_movements += 1
                continue

            keys = candidate_keys(work)

            # 같은 작곡가 안에서 기존 title/alias/catalog와 하나라도 겹치면 중복으로 판단
            if keys & composer_keys:
                skipped_duplicates += 1
                continue

            canonical_title = work.get("title", "").strip()

            if not canonical_title:
                continue

            work_id = make_id("W", work_counter, 3)
            work_counter += 1

            title_en = choose_alias_by_locale(work, "en") or canonical_title

            # 한국어 alias가 실제로 있을 때만 title_ko에 넣는다.
            # 한국어가 없는데 영문명을 복사하면 "한국어 데이터가 있는 것처럼"
            # 보이므로 빈칸으로 두고, 화면 표시 단계에서 title_en을 fallback으로 쓴다.
            title_ko = choose_alias_by_locale(work, "ko")

            work_type = work.get("type") or ""

            new_work = {
                "work_id": work_id,
                "composer_id": composer_id,
                "title_ko": title_ko,
                "title_en": title_en,
                "catalog_number": extract_catalog_number(work),
                "key_signature": "",
                "genre": TYPE_TO_KO.get(work_type, work_type),
                "form": "",
                "year_composed": "",
                "n_movements": "",
            }

            works.append(new_work)

            new_aliases, alias_counter = build_work_alias_rows(
                work_id=work_id,
                work=work,
                composer_search_name=search_name,
                alias_counter=alias_counter,
            )

            aliases.extend(new_aliases)

            # 이후 추가되는 작품과도 중복 검사할 수 있도록 바로 인덱스 갱신
            composer_keys.update(keys)

            for field in ("title_ko", "title_en", "catalog_number"):
                key = normalize(new_work[field])

                if key:
                    composer_keys.add(key)

            for alias in new_aliases:
                key = normalize(alias["alias"])

                if key:
                    composer_keys.add(key)

            source_mapping.append(
                {
                    "work_id": work_id,
                    "musicbrainz_work_id": work.get("id", ""),
                    "composer_id": composer_id,
                    "musicbrainz_artist_id": artist_mbid,
                    "source_title": canonical_title,
                }
            )

            added_works += 1
            added_for_composer += 1

        print(f"  - 추가: {added_for_composer}곡 / 누적 {added_works}곡")
        print()

    # 생성 결과 저장
    write_csv(
        OUT_DIR / "composers.csv",
        COMPOSER_COLUMNS,
        composers,
    )

    write_csv(
        OUT_DIR / "works.csv",
        WORK_COLUMNS,
        works,
    )

    write_csv(
        OUT_DIR / "work_aliases.csv",
        ALIAS_COLUMNS,
        aliases,
    )

    write_csv(
        OUT_DIR / "_source_mapping.csv",
        [
            "work_id",
            "musicbrainz_work_id",
            "composer_id",
            "musicbrainz_artist_id",
            "source_title",
        ],
        source_mapping,
    )

    report = {
        "existing_works": len(works) - added_works,
        "requested_new_works": target_new,
        "added_new_works": added_works,
        "final_works": len(works),
        "final_composers": len(composers),
        "final_aliases": len(aliases),
        "skipped_duplicates": skipped_duplicates,
        "skipped_likely_movements": skipped_movements,
        "failed_composers": failed_composers,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "MusicBrainz Web Service v2",
    }

    with (OUT_DIR / "_collection_report.json").open(
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("=" * 60)
    print("수집 완료")
    print(f"새 작품 추가: {added_works}개")
    print(f"최종 작품 수: {len(works)}개")
    print(f"최종 별칭 수: {len(aliases)}개")
    print(f"중복으로 건너뜀: {skipped_duplicates}개")
    print(f"악장 가능성이 높아 건너뜀: {skipped_movements}개")
    print(f"생성 위치: {OUT_DIR}")
    print("=" * 60)

    if added_works < target_new:
        print()
        print(
            f"주의: 목표 {target_new}곡 중 {added_works}곡만 수집했습니다."
        )
        print(
            "필요하면 TARGET_COMPOSERS를 늘리거나 "
            "--per-composer 값을 높여 다시 실행하세요."
        )

    return report


# ---------------------------------------------------------------------
# 8. 생성 CSV를 실제 data/에 적용
# ---------------------------------------------------------------------

def apply_generated() -> None:
    generated_files = [
        "composers.csv",
        "works.csv",
        "work_aliases.csv",
    ]

    for name in generated_files:
        if not (OUT_DIR / name).exists():
            raise FileNotFoundError(
                f"{OUT_DIR / name} 이 없습니다. 먼저 수집을 실행하세요."
            )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = DATA_DIR / f"backup_before_musicbrainz_{timestamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)

    for name in generated_files:
        original = DATA_DIR / name

        if original.exists():
            shutil.copy2(original, backup_dir / name)

        shutil.copy2(OUT_DIR / name, original)

    print()
    print("generated CSV를 data/에 적용했습니다.")
    print(f"기존 CSV 백업: {backup_dir}")
    print()
    print("다음 단계:")
    print("  python pipeline/01_schema.py")
    print("  python -m app.retrieve")


# ---------------------------------------------------------------------
# 9. 실행
# ---------------------------------------------------------------------


def patch_composer_ko_existing() -> None:
    """재수집 없이 기존 composers.csv와 classical.db의 한국어 작곡가명만 보정."""
    targets = [
        DATA_DIR / "composers.csv",
        OUT_DIR / "composers.csv",
    ]

    main_rows = None

    for path in targets:
        if not path.exists():
            print(f"[건너뜀] 없음: {path}")
            continue

        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            fieldnames = reader.fieldnames

        if not fieldnames:
            continue

        changed = 0

        for row in rows:
            name_en = (row.get("name_en") or "").strip()
            lookup_name = "Frédéric Chopin" if name_en == "Fryderyk Chopin" else name_en
            ko_name = COMPOSER_NAME_KO.get(lookup_name)

            if ko_name and row.get("name_ko") != ko_name:
                row["name_ko"] = ko_name
                changed += 1

        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        print(f"[한국어명 보정] {path}: {changed}명 수정")

        if path == DATA_DIR / "composers.csv":
            main_rows = rows

    db_path = ROOT / "classical.db"

    if main_rows and db_path.exists():
        con = sqlite3.connect(db_path)

        try:
            con.executemany(
                """
                UPDATE composers
                SET name_ko = ?
                WHERE composer_id = ?
                """,
                [
                    (row.get("name_ko", ""), row.get("composer_id", ""))
                    for row in main_rows
                ],
            )
            con.commit()
        finally:
            con.close()

        print(f"[DB 보정] {db_path}")

    print("한국어 작곡가명 보정 완료")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="MusicBrainz 클래식 작품 데이터 수집기",
    )

    parser.add_argument(
        "--patch-ko-only",
        action="store_true",
        help="재수집 없이 기존 composers.csv와 classical.db의 한국어 작곡가명만 보정",
    )

    parser.add_argument(
        "--target-new",
        type=int,
        default=500,
        help="기존 데이터에 새로 추가할 작품 수 (기본 500)",
    )

    parser.add_argument(
        "--per-composer",
        type=int,
        default=18,
        help="한 작곡가당 최대 추가 작품 수 (기본 18)",
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="생성 결과를 data/*.csv에 적용하고 기존 파일은 백업",
    )

    args = parser.parse_args()

    if args.patch_ko_only:
        patch_composer_ko_existing()
        return

    if args.target_new <= 0:
        raise ValueError("--target-new는 1 이상이어야 합니다.")

    if args.per_composer <= 0:
        raise ValueError("--per-composer는 1 이상이어야 합니다.")

    collect(
        target_new=args.target_new,
        per_composer=args.per_composer,
    )

    if args.apply:
        apply_generated()


if __name__ == "__main__":
    main()
