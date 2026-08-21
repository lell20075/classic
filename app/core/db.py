"""
  SQLite 데이터베이스 조회기능은 모두 이곳에 모아둘 예정

  다른 파일에서 데이터조회가 필요시 이곳에 모아놓은 함수를 import해서 사용

  from app.db import query, one
  - pipeline/01_schema.py는 초기 DB생성, 데이터 저장의 역할만 담당
  - app/db.py 는 이미 만들어진 테이블의 데이터를 조회하는 역할만 담당
  - 나중에 SQLite를 다른 DB로 교체할때 수정 범위를 줄일 수 있음
"""

"""데이터베이스에 닿는 자리를 여기 하나로 모은다.

다른 파일은 전부 이렇게 쓴다 ─
    from app.core.db import query, one, dicts
"""

import sqlite3

# 🔴 오늘 바뀐 줄 ― 어제까지는  from app.config import DB_PATH  였다
from app.core.config import DB_PATH

con = sqlite3.connect(DB_PATH)


def query(sql, params=()):
    """여러 줄을 꺼낸다. 튜플의 목록이 온다."""
    return con.execute(sql, params).fetchall()


def one(sql, params=()):
    """한 줄만 꺼낸다. 없으면 None 이 온다."""
    return con.execute(sql, params).fetchone()


def dicts(sql, params=()):
    """컬럼 이름이 붙은 딕셔너리 목록으로 꺼낸다."""
    cur = con.execute(sql, params)
    columns = [c[0] for c in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


if __name__ == "__main__":
  # C001이라는 아이디의 고객정보를 가져오는 구문
  info = one("SELECT * FROM customers WHERE customer_id = ?", ("C001",))
  print(info)
  print(dicts("SELECT * FROM customers LIMIT 5"))

