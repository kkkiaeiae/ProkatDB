"""Бизнес-логика қабаты: бос көлікті іздеу, құнды есептеу, брондау, беру, қабылдау, бас тарту, төлем.

Әр амал бір транзакцияда орындалады; деректер базасына интерфейс тек осы функциялар арқылы жазады.
"""
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

LATE_FACTOR = 1.5          # кешіктірілген әр тәулік тарифтің 1,5 еселенген бағасымен төленеді
MIN_AGE = 21               # клиенттің ең төменгі жасы
MIN_EXPERIENCE = 2         # жүргізу өтілі, жыл


class RentalError(Exception):
    """Бизнес-ереже бұзылғанда шығатын түсінікті қате."""


@contextmanager
def transaction(conn):
    """Блоктағы барлық амалдарды бір транзакцияда орындайды."""
    try:
        yield
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def days_between(start, end):
    return (parse_date(end) - parse_date(start)).days


def years_between(earlier, later):
    a, b = parse_date(earlier), parse_date(later)
    return b.year - a.year - ((b.month, b.day) < (a.month, a.day))


def _rental(conn, rental_id):
    r = conn.execute("SELECT * FROM rentals WHERE rental_id = ?", (rental_id,)).fetchone()
    if r is None:
        raise RentalError("Шарт табылмады.")
    return r


def check_client(conn, client_id, on_date):
    """Клиенттің жасын, жүргізу өтілін және «қара тізімді» тексереді."""
    c = conn.execute("SELECT * FROM clients WHERE client_id = ?", (client_id,)).fetchone()
    if c is None:
        raise RentalError("Клиент табылмады.")
    if c["is_blacklisted"]:
        raise RentalError("Клиент қара тізімде.")
    if years_between(c["birth_date"], on_date) < MIN_AGE:
        raise RentalError(f"Клиенттің жасы {MIN_AGE}-ден кем.")
    if years_between(c["license_date"], on_date) < MIN_EXPERIENCE:
        raise RentalError(f"Жүргізу өтілі {MIN_EXPERIENCE} жылдан кем.")
    return c


# ---------------------------------------------------------------------------
# Бос көліктерді іздеу
# ---------------------------------------------------------------------------
AVAILABLE_SQL = """
SELECT c.car_id, c.plate_no, c.brand || ' ' || c.model AS car, c.year, c.transmission,
       c.seats, cc.name AS class_name, cc.daily_rate, cc.deposit, b.name AS branch
FROM cars c
JOIN car_classes cc ON cc.class_id = c.class_id
JOIN branches b ON b.branch_id = c.branch_id
WHERE c.status IN ('Қолжетімді', 'Жалда')
  AND NOT EXISTS (SELECT 1 FROM rentals r
                  WHERE r.car_id = c.car_id
                    AND r.status IN ('Брондалған', 'Белсенді')
                    AND r.start_date < :end AND r.end_date > :start)
  AND (:class_id IS NULL OR c.class_id = :class_id)
  AND (:branch_id IS NULL OR c.branch_id = :branch_id)
ORDER BY cc.daily_rate, c.brand, c.model
"""


def find_available_cars(conn, start, end, class_id=None, branch_id=None):
    """Көрсетілген күндері бос тұрған көліктердің тізімі."""
    if days_between(start, end) < 1:
        raise RentalError("Қайтару күні алу күнінен кейін болуы керек.")
    return conn.execute(AVAILABLE_SQL, {"start": start, "end": end,
                                        "class_id": class_id, "branch_id": branch_id}).fetchall()


# ---------------------------------------------------------------------------
# Құнды есептеу
# ---------------------------------------------------------------------------
def quote(conn, car_id, start, end, service_ids=()):
    """Жалдаудың алдын ала құнын есептейді: тариф × тәулік + қызметтер."""
    days = days_between(start, end)
    if days < 1:
        raise RentalError("Жалдау мерзімі кемінде 1 тәулік.")
    car = conn.execute("""SELECT cc.daily_rate, cc.deposit FROM cars c
                          JOIN car_classes cc ON cc.class_id = c.class_id
                          WHERE c.car_id = ?""", (car_id,)).fetchone()
    if car is None:
        raise RentalError("Көлік табылмады.")
    lines = []
    for sid in service_ids:
        s = conn.execute("SELECT * FROM services WHERE service_id = ?", (sid,)).fetchone()
        if s is None:
            raise RentalError("Қызмет табылмады.")
        qty = days if s["pricing"] == "тәулігіне" else 1
        lines.append((s["service_id"], s["name"], s["price"], qty))
    base = days * car["daily_rate"]
    extras = sum(price * qty for _, _, price, qty in lines)
    return {"days": days, "daily_rate": car["daily_rate"], "base": base, "services": lines,
            "services_total": extras, "total": base + extras, "deposit": car["deposit"]}


# ---------------------------------------------------------------------------
# Шарттың өмірлік циклі: брондау → беру → қабылдау (немесе бас тарту)
# ---------------------------------------------------------------------------
def create_booking(conn, client_id, car_id, start, end, pickup_branch_id, return_branch_id,
                   service_ids=(), employee_id=None, created_at=None):
    """Жаңа брондау жасайды және оның нөмірін қайтарады."""
    check_client(conn, client_id, start)
    q = quote(conn, car_id, start, end, service_ids)
    try:
        with transaction(conn):
            cur = conn.execute(
                """INSERT INTO rentals (client_id, car_id, employee_id, pickup_branch_id,
                                       return_branch_id, start_date, end_date, daily_rate, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Брондалған',
                           COALESCE(?, datetime('now')))""",
                (client_id, car_id, employee_id, pickup_branch_id, return_branch_id,
                 start, end, q["daily_rate"], created_at))
            rental_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO rental_services (rental_id, service_id, quantity, price) VALUES (?, ?, ?, ?)",
                [(rental_id, sid, qty, price) for sid, _, price, qty in q["services"]])
    except sqlite3.IntegrityError as e:       # триггерлердің қатесі
        raise RentalError(str(e)) from e
    return rental_id


def issue_car(conn, rental_id, start_mileage=None):
    """Көлікті клиентке береді: шарт «Белсенді», спидометр жазылады; триггер көлікті «Жалда» етеді."""
    r = _rental(conn, rental_id)
    if r["status"] != "Брондалған":
        raise RentalError("Тек «Брондалған» шарт бойынша көлік беруге болады.")
    car = conn.execute("SELECT mileage, status FROM cars WHERE car_id = ?", (r["car_id"],)).fetchone()
    if car["status"] != "Қолжетімді":
        raise RentalError("Көлік қазір беруге дайын емес (алдыңғы шарт жабылмаған).")
    km = car["mileage"] if start_mileage in (None, "") else int(start_mileage)
    if km < car["mileage"]:
        raise RentalError("Спидометр көрсеткіші көліктің жүрісінен кем болмауы керек.")
    with transaction(conn):
        conn.execute("UPDATE rentals SET status = 'Белсенді', start_mileage = ? WHERE rental_id = ?",
                     (km, rental_id))


def return_car(conn, rental_id, actual_date, end_mileage, damage_amount=0, damage_note=None):
    """Көлікті қабылдайды, айыппұлдарды есептейді, шартты жабады. Айыппұлдар тізімін қайтарады."""
    r = _rental(conn, rental_id)
    if r["status"] != "Белсенді":
        raise RentalError("Тек «Белсенді» шарт бойынша көлікті қабылдауға болады.")
    if parse_date(actual_date) < parse_date(r["start_date"]):
        raise RentalError("Қайтару күні алу күнінен ерте болмауы керек.")
    end_mileage = int(end_mileage)
    if end_mileage < r["start_mileage"]:
        raise RentalError("Қайтарғандағы спидометр бергендегіден кем болмауы керек.")
    cls = conn.execute("""SELECT cc.* FROM cars c JOIN car_classes cc ON cc.class_id = c.class_id
                          WHERE c.car_id = ?""", (r["car_id"],)).fetchone()
    penalties = []
    late_days = days_between(r["end_date"], actual_date)
    if late_days > 0:
        penalties.append(("Кешіктіру", f"{late_days} тәулікке кешіктірілді",
                          round(late_days * r["daily_rate"] * LATE_FACTOR, 2)))
    days_used = max(days_between(r["start_date"], actual_date), 1)
    over_km = (end_mileage - r["start_mileage"]) - cls["km_limit_day"] * days_used
    if over_km > 0:
        penalties.append(("Лимиттен тыс жүріс", f"Лимиттен {over_km} км артық",
                          round(over_km * cls["extra_km_price"], 2)))
    if damage_amount and float(damage_amount) > 0:
        penalties.append(("Зақым", damage_note or "Кузов зақымы", float(damage_amount)))
    with transaction(conn):
        conn.executemany("INSERT INTO penalties (rental_id, kind, description, amount) VALUES (?, ?, ?, ?)",
                         [(rental_id, k, d, a) for k, d, a in penalties])
        conn.execute("""UPDATE rentals SET actual_return_date = ?, end_mileage = ?, status = 'Аяқталған'
                        WHERE rental_id = ?""", (str(actual_date)[:10], end_mileage, rental_id))
    return penalties


def cancel_booking(conn, rental_id, client_id=None, on_date=None):
    """Брондаудан бас тарту. client_id берілсе — тек өз брондауын болдыра алады.
    Алдын ала төленген сома «Қайтарым» ретінде тіркеледі; қайтарылған соманы қайтарады."""
    r = _rental(conn, rental_id)
    if client_id is not None and r["client_id"] != client_id:
        raise RentalError("Бұл брондау сізге тиесілі емес.")
    if r["status"] != "Брондалған":
        raise RentalError("Тек «Брондалған» күйдегі шарттан бас тартуға болады.")
    paid = balance(conn, rental_id)["paid"]
    with transaction(conn):
        conn.execute("UPDATE rentals SET status = 'Күші жойылған' WHERE rental_id = ?", (rental_id,))
        if paid > 0:                           # алдын ала төлем толық қайтарылады
            conn.execute("""INSERT INTO payments (rental_id, paid_at, amount, method, purpose)
                            VALUES (?, ?, ?, 'Аударым', 'Қайтарым')""",
                         (rental_id, on_date or date.today().isoformat(), paid))
    return paid


# ---------------------------------------------------------------------------
# Төлемдер
# ---------------------------------------------------------------------------
def balance(conn, rental_id):
    """Шарттың сомасы, төленгені және қалдығы (v_rental_balance көрінісінен)."""
    row = conn.execute("SELECT * FROM v_rental_balance WHERE rental_id = ?", (rental_id,)).fetchone()
    if row is None:
        raise RentalError("Шарт табылмады.")
    return dict(row)


def add_payment(conn, rental_id, amount, method="Карта", purpose="Қорытынды төлем", paid_at=None):
    """Шарт бойынша төлем қабылдайды."""
    r = _rental(conn, rental_id)
    if r["status"] == "Күші жойылған":
        raise RentalError("Күші жойылған шарт бойынша төлем қабылданбайды.")
    amount = round(float(amount), 2)
    if amount <= 0:
        raise RentalError("Төлем сомасы оң болуы керек.")
    try:
        with transaction(conn):
            cur = conn.execute("""INSERT INTO payments (rental_id, paid_at, amount, method, purpose)
                                  VALUES (?, ?, ?, ?, ?)""",
                               (rental_id, paid_at or date.today().isoformat(), amount, method, purpose))
    except sqlite3.IntegrityError as e:
        raise RentalError(str(e)) from e
    return cur.lastrowid
