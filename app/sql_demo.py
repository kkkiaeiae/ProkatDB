"""Курстық жұмыстың 2.3-бөліміндегі SQL сұратымдары және олардың нәтижелері.

Іске қосу:  python sql_demo.py
rental.db өзгермейді: мысалдар оның уақытша көшірмесінде орындалады.
"""
import shutil
import sqlite3
import tempfile
from pathlib import Path

import db


def title(text):
    print(f"\n=== {text} ===")


def show(conn, sql, params=(), limit=12):
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    print("  " + " | ".join(cols))
    for r in rows[:limit]:
        print("  " + " | ".join(str(v) for v in tuple(r)))
    if len(rows) > limit:
        print(f"  ... барлығы {len(rows)} жол")
    return rows


def main():
    tmp = Path(tempfile.mkdtemp())
    shutil.copy(db.DB_PATH, tmp / "demo.db")
    conn = db.connect(tmp / "demo.db")

    # 1. Деректер базасын құру, қосу және ажырату
    title("ATTACH / DETACH: I тоқсанның аяқталған шарттарын мұрағатқа көшіру")
    archive = tmp / "archive.db"
    conn.execute("ATTACH DATABASE ? AS archive", (str(archive),))
    conn.execute("""CREATE TABLE archive.rentals_q1 AS
                    SELECT * FROM main.rentals
                    WHERE status = 'Аяқталған' AND start_date < '2026-04-01'""")
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM archive.rentals_q1").fetchone()[0]
    print(f"  archive.rentals_q1 кестесіне {n} шарт көшірілді")
    conn.execute("DETACH DATABASE archive")
    print("  DETACH кейінгі базалар:", [r["name"] for r in conn.execute("SELECT name FROM pragma_database_list")])

    # 2. Кестелер және байланыстар
    title("sqlite_master және pragma_foreign_key_list")
    show(conn, "SELECT type, COUNT(*) AS n FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' GROUP BY type")
    show(conn, """SELECT m.name AS "table", f."from", f."table" AS ref, f.on_delete
                  FROM sqlite_master m, pragma_foreign_key_list(m.name) f
                  WHERE m.type = 'table' ORDER BY 1, 2""", limit=20)

    # 3. Енгізу, өзгерту, жою
    title("INSERT / UPDATE / DELETE")
    cur = conn.execute("INSERT INTO services (name, price, pricing) VALUES ('Велосипед тіркемесі', 3000, 'тәулігіне')")
    sid = cur.lastrowid
    print(f"  INSERT: service_id = {sid}")
    conn.execute("UPDATE services SET price = ROUND(price * 1.1) WHERE service_id = ?", (sid,))
    print("  UPDATE: баға =", conn.execute("SELECT price FROM services WHERE service_id = ?", (sid,)).fetchone()[0])
    conn.execute("DELETE FROM services WHERE service_id = ?", (sid,))
    print("  DELETE: жойылды, қалған қызметтер:", conn.execute("SELECT COUNT(*) FROM services").fetchone()[0])
    conn.commit()

    # 4. Тұтастық шектеулері мен триггерлер (8-кесте)
    title("Тұтастық шектеулері мен триггерлер")
    busy = conn.execute("SELECT car_id, start_date, end_date FROM rentals WHERE status = 'Брондалған' LIMIT 1").fetchone()
    bad = conn.execute("SELECT client_id FROM clients WHERE is_blacklisted = 1").fetchone()[0]
    checks = [
        ("Бос емес көлікті қабаттасатын күнге брондау",
         "INSERT INTO rentals (client_id, car_id, pickup_branch_id, return_branch_id, start_date, end_date, daily_rate) "
         "VALUES (2, ?, 1, 1, ?, ?, 15000)", (busy["car_id"], busy["start_date"], busy["end_date"])),
        ("Қара тізімдегі клиентке шарт",
         "INSERT INTO rentals (client_id, car_id, pickup_branch_id, return_branch_id, start_date, end_date, daily_rate) "
         "VALUES (?, 1, 1, 1, '2027-05-01', '2027-05-03', 15000)", (bad,)),
        ("Қайтару күні алу күнінен ерте",
         "INSERT INTO rentals (client_id, car_id, pickup_branch_id, return_branch_id, start_date, end_date, daily_rate) "
         "VALUES (1, 1, 1, 1, '2027-05-05', '2027-05-01', 15000)", ()),
        ("ЖСН 12 цифрдан тұрмайды", "UPDATE clients SET iin = '12345' WHERE client_id = 1", ()),
        ("Шарттары бар көлікті жою", "DELETE FROM cars WHERE car_id = 1", ()),
        ("Бір қызметті бір шартқа екі рет қосу",
         "INSERT INTO rental_services SELECT rental_id, service_id, 1, price FROM rental_services LIMIT 1", ()),
    ]
    for name, sql, params in checks:
        try:
            conn.execute(sql, params)
            print(f"  {name}: ҚАТЕ ШЫҚПАДЫ")
        except sqlite3.IntegrityError as e:
            print(f"  {name}: {e}")
        conn.rollback()

    # 5. Бір кестелі іріктеулер
    title("Жеті орындық немесе механикалық беріліс қорабы бар көліктер")
    show(conn, """SELECT plate_no, brand, model, seats, transmission FROM cars
                  WHERE seats >= 7 OR transmission = 'Механика' ORDER BY seats DESC""")
    title("Кластардың тарифтері (кему ретімен)")
    show(conn, "SELECT name, daily_rate, deposit FROM car_classes ORDER BY daily_rate DESC")

    # 6. Бірнеше кестелік іріктеулер
    title("Қазір жалда тұрған көліктер (4 кесте JOIN)")
    show(conn, """SELECT r.rental_id, cl.last_name || ' ' || cl.first_name AS client,
                         c.brand || ' ' || c.model AS car, cc.name AS class, r.start_date, r.end_date
                  FROM rentals r
                  JOIN clients cl ON cl.client_id = r.client_id
                  JOIN cars c ON c.car_id = r.car_id
                  JOIN car_classes cc ON cc.class_id = c.class_id
                  WHERE r.status = 'Белсенді'
                  ORDER BY r.end_date""")
    title("Шарттың қызметтері («көп–көп» байланысы)")
    rid = conn.execute("SELECT rental_id FROM rental_services GROUP BY rental_id HAVING COUNT(*) >= 3 LIMIT 1").fetchone()[0]
    show(conn, """SELECT rs.rental_id, s.name, rs.quantity, rs.price, rs.quantity * rs.price AS amount
                  FROM rental_services rs JOIN services s ON s.service_id = rs.service_id
                  WHERE rs.rental_id = ?""", (rid,))

    # 7. Сүзгілеу
    title("BETWEEN: қазанға жоспарланған брондаулар")
    show(conn, """SELECT rental_id, car_id, start_date, end_date FROM rentals
                  WHERE status = 'Брондалған' AND start_date BETWEEN '2026-10-08' AND '2026-10-31'""")
    title("NOT EXISTS + IN: 12–15 қазанда бос тұрған Комфорт/Кроссовер көліктері")
    show(conn, """SELECT c.plate_no, c.brand || ' ' || c.model AS car FROM cars c
                  WHERE NOT EXISTS (SELECT 1 FROM rentals r
                                    WHERE r.car_id = c.car_id AND r.status IN ('Брондалған', 'Белсенді')
                                      AND r.start_date < '2026-10-15' AND r.end_date > '2026-10-12')
                    AND c.class_id IN (2, 3)""")
    title("Ішкі сұратым: орташа шарттан 3 есе қымбат шарттар")
    show(conn, """SELECT rental_id, total FROM v_rental_balance
                  WHERE status = 'Аяқталған'
                    AND total > (SELECT 3 * AVG(total) FROM v_rental_balance WHERE status = 'Аяқталған')
                  ORDER BY total DESC""")
    title("LIKE: mail.kz поштасы бар, тегі «Е» әрпінен басталатын клиенттер")
    show(conn, "SELECT last_name, first_name, email FROM clients WHERE email LIKE '%@mail.kz' AND last_name LIKE 'Е%'")

    # 8. Топтау, HAVING, CTE, терезелік функция
    title("HAVING: кемінде 15 шарты бар тұрақты клиенттер")
    show(conn, """SELECT cl.last_name || ' ' || cl.first_name AS client, COUNT(*) AS rentals
                  FROM rentals r JOIN clients cl ON cl.client_id = r.client_id
                  WHERE r.status = 'Аяқталған'
                  GROUP BY r.client_id
                  HAVING COUNT(*) >= 15
                  ORDER BY rentals DESC""")
    title("RANK() OVER (PARTITION BY): кластағы көліктер рейтингі")
    show(conn, """SELECT class, car, revenue,
                         RANK() OVER (PARTITION BY class ORDER BY revenue DESC) AS rank_in_class
                  FROM (SELECT cc.name AS class, c.brand || ' ' || c.model || ' (' || c.plate_no || ')' AS car,
                               CAST(SUM(b.total) AS INTEGER) AS revenue
                        FROM v_rental_balance b
                        JOIN cars c ON c.car_id = b.car_id
                        JOIN car_classes cc ON cc.class_id = c.class_id
                        WHERE b.status <> 'Күші жойылған'
                        GROUP BY c.car_id)
                  ORDER BY class, rank_in_class""", limit=20)

    db.close(conn)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
