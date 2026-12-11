"""
삽입 SQL(Embedded SQL) 적재 프로그램 : CSV 11개 -> MySQL jellyfish DB
사용법: pip install pymysql pandas
        먼저 SQL1_create_tables.sql 실행 -> python load_db.py -> SQL2_views.sql 실행
"""
import os, math, pandas as pd, pymysql

DB = dict(host="localhost", port=3306, user="root", password=os.environ.get("MYSQL_PWD", ""),
          database="jellyfish", charset="utf8mb4")
HERE = os.path.dirname(os.path.abspath(__file__))

# 외래키를 고려한 적재 순서 (부모 테이블 먼저)
TABLES = [("관측소", "03_관측소.csv"), ("권역", "01_권역.csv"), ("시군", "02_시군.csv"),
          ("해수욕장", "04_해수욕장.csv"), ("관측자료", "05_관측자료.csv"), ("주간보고", "06_주간보고.csv"),
          ("어종", "07_어종.csv"), ("출현기록", "08_출현기록.csv"), ("설문지점", "09_설문지점.csv"),
          ("설문응답", "10_설문응답.csv"), ("권역예측", "11_권역예측.csv")]


def clean(v):
    """pandas 결측(NaN, NA)을 SQL NULL(None)로 바꾼다."""
    if v is None or v is pd.NA:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if hasattr(v, "item"):          # numpy 숫자 -> 파이썬 숫자
        return v.item()
    return v


def load(conn, table, file):
    df = pd.read_csv(os.path.join(HERE, file), encoding="utf-8-sig", dtype={"보고코드": str})
    if df.empty:
        print(f"{table}: 0행 (모델 실행 후 채워짐)")
        return
    cols = ", ".join(df.columns)
    marks = ", ".join(["%s"] * len(df.columns))
    sql = f"INSERT INTO {table} ({cols}) VALUES ({marks})"          # 매개변수 바인딩
    rows = [tuple(clean(v) for v in r) for r in df.itertuples(index=False)]
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        print(f"{table}: {cur.fetchone()[0]}행 적재")


def main():
    conn = pymysql.connect(**DB, autocommit=False)
    try:
        for table, file in TABLES:
            load(conn, table, file)
        conn.commit()                                                 # 전체 성공 시 커밋
        print("적재 완료")
    except Exception as e:
        conn.rollback()                                               # 하나라도 실패하면 전부 취소
        print("오류로 롤백:", e)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
