"""설정 ― 프로그램 전체가 함께 쓰는 값을 여기 모은다.

지금은 경로와 2일차에 더한 모델 이름뿐이다. 수업이 진행되면서 여기가 늘어난다 ―
    3일차  벡터 차원 · 소수점 자리
    4일차  LLM 주소와 모델 이름
    6일차  로컬/상용 스위치

다른 파일은 전부 이렇게 쓴다 ─
    from app.core.config import DATA_DIR, DB_PATH
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

DATA_DIR = ROOT / "data"
DB_PATH = ROOT / "classical.db"

# ─────────────────────────────────────────────────────────────
# 2일차 ― 글을 자를 때 쓰는 값
# ─────────────────────────────────────────────────────────────

EMBED_TOKENIZER = "intfloat/multilingual-e5-small"
EMBED_MAX_TOKENS = 512
EMBED_MODEL = "intfloat/multilingual-e5-small"

# 🔴 오늘 더한 줄 ― sqlite3 는 파일이 없으면 조용히 새로 만든다.
#    그래서 경로가 틀려도 오류가 안 난다. 죽이지는 않고 경로만 눈에 보이게 한다
if not Path(DB_PATH).exists():
    print(f"알림: DB 가 아직 없다 -> {DB_PATH}")
