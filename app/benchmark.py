"""Эксперимент: индекстердің бос көлікті іздеуге, қабаттасу тексерісіне және енгізуге әсері.

Курстық жұмыстағы сұлбамен 300 көлік, 5000 клиент және 300 000 шарты бар база құрылады. Әр сұратым
индекссіз және индекспен бес рет орындалып, уақыттың медианасы алынады; жоспар EXPLAIN QUERY PLAN арқылы
анықталады. Іске қосу:  python benchmark.py   (нәтиже benchmark_results.json файлына да жазылады)
"""
import json
import platform
import random
import sqlite3
import statistics
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

import db
import services as svc

N_CARS, N_CLIENTS, N_RENTALS = 300, 5000, 300_000
REPEAT = 5
INDEXES = ["idx_cars_class", "idx_rentals_car_dates", "idx_rentals_client", "idx_rentals_status", "idx_payments_rental"]


def build(path):
    random.seed(42)
    conn = db.connect(path)
    db.create_schema(conn)
    conn.execute("INSERT INTO branches VALUES (1, 'Тест', 'Астана', 'Тест к-сі', NULL)")
    conn.executemany("INSERT INTO car_classes VALUES (?, ?, ?, 0, 300, 50)",
                     [(i, f"Класс {i}", 10000 + i * 5000) for i in range(1, 6)])
    conn.executemany("INSERT INTO cars (plate_no, brand, model, year, transmission, seats, class_id, branch_id) "
                     "VALUES (?, 'Kia', 'Rio', 2024, 'Автомат', 5, ?, 1)",
                     [(f"{i:03d} BNM 01", i % 5 + 1) for i in range(1, N_CARS + 1)])
    conn.executemany("INSERT INTO clients (last_name, first_name, iin, birth_date, phone, license_no, license_date) "
                     "VALUES ('Тест', 'Клиент', ?, '1990-01-01', '+7', ?, '2010-01-01')",
                     [(f"{i:012d}", f"B {i:06d}") for i in range(1, N_CLIENTS + 1)])
    # Жүктеу кезінде триггерлер уақытша алынады: шарттар әр көлік үшін қабаттаспай генерацияланады
    triggers = conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
    for t in triggers:
        conn.execute(f"DROP TRIGGER {t['name']}")
    per_car = N_RENTALS // N_CARS
    rows = []
    for car in range(1, N_CARS + 1):
        d = date(2023, 1, 1)
        for _ in range(per_car):
            d += timedelta(days=random.randint(0, 2))
            days = random.randint(1, 5)
            rows.append((random.randint(1, N_CLIENTS), car, d.isoformat(), (d + timedelta(days=days)).isoformat(),
                         15000, "Аяқталған"))
            d += timedelta(days=days)
    conn.executemany("INSERT INTO rentals (client_id, car_id, pickup_branch_id, return_branch_id, start_date, "
                     "end_date, daily_rate, status) VALUES (?, ?, 1, 1, ?, ?, ?, ?)", rows)
    for t in triggers:
        conn.execute(t["sql"])
    conn.commit()
    conn.execute("ANALYZE")
    return conn, rows


QUERIES = {
    "Q1": ("Бос көліктерді іздеу (3 тәулік)", svc.AVAILABLE_SQL,
           {"start": "2024-06-10", "end": "2024-06-13", "class_id": None, "branch_id": None}),
    "Q2": ("Бір көліктің қабаттасуын тексеру (триггер шарты)",
           "SELECT 1 FROM rentals r WHERE r.car_id = :car AND r.status IN ('Брондалған', 'Белсенді') "
           "AND r.start_date < :end AND r.end_date > :start",
           {"car": 150, "start": "2024-06-10", "end": "2024-06-13"}),
    "Q3": ("Бір клиенттің жалдау тарихы",
           "SELECT * FROM rentals WHERE client_id = :c ORDER BY start_date DESC", {"c": 2500}),
    "Q4": ("Айлар бойынша түсім (толық агрегация)",
           "SELECT substr(start_date, 1, 7), COUNT(*), SUM(daily_rate) FROM rentals "
           "WHERE status = 'Аяқталған' GROUP BY 1", {}),
}


def measure(conn, sql, params):
    times = []
    for _ in range(REPEAT):
        t = time.perf_counter()
        conn.execute(sql, params).fetchall()
        times.append((time.perf_counter() - t) * 1000)
    plan = "; ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params))
    return statistics.median(times), plan


def insert_bookings(conn, n=2000):
    """Триггер тексеретін n брондауды бір транзакцияда енгізу уақыты (мс)."""
    slots = random.sample([(car, m, d) for car in range(1, N_CARS + 1) for m in range(1, 13)
                           for d in range(1, 28, 3)], n)     # бір-бірімен қабаттаспайтын n брондау
    rows = [(random.randint(1, N_CLIENTS), car, f"2030-{m:02d}-{d:02d}", f"2030-{m:02d}-{d + 2:02d}")
            for car, m, d in slots]
    t = time.perf_counter()
    ok = 0
    for r in rows:
        try:
            conn.execute("INSERT INTO rentals (client_id, car_id, pickup_branch_id, return_branch_id, start_date, "
                         "end_date, daily_rate) VALUES (?, ?, 1, 1, ?, ?, 15000)", r)
            ok += 1
        except sqlite3.IntegrityError:
            pass
    ms = (time.perf_counter() - t) * 1000
    conn.rollback()
    return ms, ok


def main():
    tmp = Path(tempfile.mkdtemp())
    path = tmp / "bench.db"
    t = time.perf_counter()
    conn, _ = build(path)
    size = path.stat().st_size / 2**20
    print(f"База құрылды: {N_CARS} көлік, {N_CLIENTS} клиент, {N_RENTALS:,} шарт, {size:.1f} МБ, "
          f"{time.perf_counter() - t:.0f} с")
    index_sql = {r["name"]: r["sql"] for r in conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")}
    result = {"env": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
                      "size_mb": round(size, 1)}, "queries": {}}
    for mode in ("without", "with"):
        if mode == "without":
            for name in INDEXES:
                conn.execute(f"DROP INDEX {name}")
        else:
            for name in INDEXES:
                conn.execute(index_sql[name])
        conn.execute("ANALYZE")
        conn.commit()
        for key, (title, sql, params) in QUERIES.items():
            ms, plan = measure(conn, sql, params)
            result["queries"].setdefault(key, {"name": title})[mode] = {"ms": ms, "plan": plan}
        ms, ok = insert_bookings(conn)
        result.setdefault("insert", {})[mode] = {"ms": ms, "inserted": ok}
    for key, q in result["queries"].items():
        a, b = q["without"]["ms"], q["with"]["ms"]
        print(f"{key}. {q['name']:<50} индекссіз {a:9.2f} мс   индекспен {b:8.2f} мс   ×{a / b:.0f}")
    a, b = result["insert"]["without"]["ms"], result["insert"]["with"]["ms"]
    print(f"2000 брондауды енгізу (триггермен)  индекссіз {a:9.0f} мс   индекспен {b:8.0f} мс   ×{a / b:.0f}")
    conn.close()
    Path(__file__).with_name("benchmark_results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()


if __name__ == "__main__":
    main()
