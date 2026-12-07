"""Деректер қабаты: қосылу, сұлба, аутентификация, тұтастық тексерісі, резервтік көшірме."""
import hashlib
import hmac
import os
import sqlite3
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "rental.db"
ITERATIONS = 100_000

SCHEMA_SQL = """
-- Филиалдар: көлікті беру және қабылдау пункттері
CREATE TABLE IF NOT EXISTS branches (
    branch_id   INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    city        TEXT NOT NULL,
    address     TEXT NOT NULL,
    phone       TEXT
);

-- Көлік кластары және тарифтер
CREATE TABLE IF NOT EXISTS car_classes (
    class_id        INTEGER PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    daily_rate      REAL NOT NULL CHECK (daily_rate > 0),
    deposit         REAL NOT NULL DEFAULT 0 CHECK (deposit >= 0),
    km_limit_day    INTEGER NOT NULL DEFAULT 300 CHECK (km_limit_day > 0),
    extra_km_price  REAL NOT NULL DEFAULT 0 CHECK (extra_km_price >= 0)
);

-- Көліктер
CREATE TABLE IF NOT EXISTS cars (
    car_id        INTEGER PRIMARY KEY,
    plate_no      TEXT NOT NULL UNIQUE,
    brand         TEXT NOT NULL,
    model         TEXT NOT NULL,
    year          INTEGER NOT NULL CHECK (year BETWEEN 2010 AND 2030),
    color         TEXT,
    transmission  TEXT NOT NULL CHECK (transmission IN ('Автомат', 'Механика')),
    seats         INTEGER NOT NULL CHECK (seats BETWEEN 2 AND 9),
    mileage       INTEGER NOT NULL DEFAULT 0 CHECK (mileage >= 0),
    status        TEXT NOT NULL DEFAULT 'Қолжетімді'
                  CHECK (status IN ('Қолжетімді', 'Жалда', 'Техникалық қызметте', 'Есептен шығарылған')),
    class_id      INTEGER NOT NULL REFERENCES car_classes(class_id) ON DELETE RESTRICT,
    branch_id     INTEGER NOT NULL REFERENCES branches(branch_id) ON DELETE RESTRICT
);

-- Клиенттер
CREATE TABLE IF NOT EXISTS clients (
    client_id       INTEGER PRIMARY KEY,
    last_name       TEXT NOT NULL,
    first_name      TEXT NOT NULL,
    iin             TEXT NOT NULL UNIQUE CHECK (length(iin) = 12 AND iin NOT GLOB '*[^0-9]*'),
    birth_date      TEXT NOT NULL,
    phone           TEXT NOT NULL,
    email           TEXT UNIQUE CHECK (email IS NULL OR email LIKE '%_@_%._%'),
    license_no      TEXT NOT NULL UNIQUE,
    license_date    TEXT NOT NULL,
    registered_at   TEXT NOT NULL DEFAULT (date('now')),
    is_blacklisted  INTEGER NOT NULL DEFAULT 0 CHECK (is_blacklisted IN (0, 1))
);

-- Қызметкерлер (прокат менеджерлері)
CREATE TABLE IF NOT EXISTS employees (
    employee_id  INTEGER PRIMARY KEY,
    full_name    TEXT NOT NULL,
    position     TEXT NOT NULL,
    phone        TEXT,
    branch_id    INTEGER NOT NULL REFERENCES branches(branch_id) ON DELETE RESTRICT
);

-- Қосымша қызметтер (балалар орындығы, навигатор, сақтандыру ...)
CREATE TABLE IF NOT EXISTS services (
    service_id  INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    price       REAL NOT NULL CHECK (price >= 0),
    pricing     TEXT NOT NULL CHECK (pricing IN ('тәулігіне', 'бір рет'))
);

-- Жалдау шарттары (брондау → беру → қайтару)
CREATE TABLE IF NOT EXISTS rentals (
    rental_id           INTEGER PRIMARY KEY,
    client_id           INTEGER NOT NULL REFERENCES clients(client_id) ON DELETE RESTRICT,
    car_id              INTEGER NOT NULL REFERENCES cars(car_id) ON DELETE RESTRICT,
    employee_id         INTEGER REFERENCES employees(employee_id) ON DELETE SET NULL,
    pickup_branch_id    INTEGER NOT NULL REFERENCES branches(branch_id) ON DELETE RESTRICT,
    return_branch_id    INTEGER NOT NULL REFERENCES branches(branch_id) ON DELETE RESTRICT,
    start_date          TEXT NOT NULL,
    end_date            TEXT NOT NULL,
    actual_return_date  TEXT,
    start_mileage       INTEGER CHECK (start_mileage >= 0),
    end_mileage         INTEGER,
    daily_rate          REAL NOT NULL CHECK (daily_rate > 0),
    status              TEXT NOT NULL DEFAULT 'Брондалған'
                        CHECK (status IN ('Брондалған', 'Белсенді', 'Аяқталған', 'Күші жойылған')),
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (end_date > start_date),
    CHECK (end_mileage IS NULL OR end_mileage >= start_mileage),
    CHECK (actual_return_date IS NULL OR actual_return_date >= start_date)
);

-- Шартқа қосылған қызметтер («көп–көп» байланысының аралық кестесі)
CREATE TABLE IF NOT EXISTS rental_services (
    rental_id   INTEGER NOT NULL REFERENCES rentals(rental_id) ON DELETE CASCADE,
    service_id  INTEGER NOT NULL REFERENCES services(service_id) ON DELETE RESTRICT,
    quantity    INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    price       REAL NOT NULL CHECK (price >= 0),
    PRIMARY KEY (rental_id, service_id)
);

-- Төлемдер ('Қайтарым' — клиентке қайтарылған сома)
CREATE TABLE IF NOT EXISTS payments (
    payment_id  INTEGER PRIMARY KEY,
    rental_id   INTEGER NOT NULL REFERENCES rentals(rental_id) ON DELETE CASCADE,
    paid_at     TEXT NOT NULL,
    amount      REAL NOT NULL CHECK (amount > 0),
    method      TEXT NOT NULL CHECK (method IN ('Карта', 'Қолма-қол', 'Аударым')),
    purpose     TEXT NOT NULL CHECK (purpose IN ('Алдын ала төлем', 'Қорытынды төлем', 'Айыппұл', 'Қайтарым'))
);

-- Айыппұлдар мен зақымдар (кешіктіру, лимиттен тыс жүріс, зақым)
CREATE TABLE IF NOT EXISTS penalties (
    penalty_id   INTEGER PRIMARY KEY,
    rental_id    INTEGER NOT NULL REFERENCES rentals(rental_id) ON DELETE CASCADE,
    kind         TEXT NOT NULL CHECK (kind IN ('Кешіктіру', 'Лимиттен тыс жүріс', 'Зақым', 'Жол айыппұлы')),
    description  TEXT,
    amount       REAL NOT NULL CHECK (amount > 0)
);

-- Жүйе пайдаланушылары: менеджер немесе клиент
CREATE TABLE IF NOT EXISTS users (
    user_id        INTEGER PRIMARY KEY,
    username       TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,
    salt           TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('manager', 'client')),
    client_id      INTEGER UNIQUE REFERENCES clients(client_id) ON DELETE CASCADE,
    employee_id    INTEGER REFERENCES employees(employee_id) ON DELETE SET NULL,
    CHECK ((role = 'client') = (client_id IS NOT NULL))
);

-- Индекстер
CREATE INDEX IF NOT EXISTS idx_cars_class         ON cars(class_id);
CREATE INDEX IF NOT EXISTS idx_rentals_car_dates  ON rentals(car_id, start_date, end_date);
CREATE INDEX IF NOT EXISTS idx_rentals_client     ON rentals(client_id);
CREATE INDEX IF NOT EXISTS idx_rentals_status     ON rentals(status);
CREATE INDEX IF NOT EXISTS idx_payments_rental    ON payments(rental_id);

-- Триггер 1: бір көлікті қабаттасатын күндерге екі рет брондауға болмайды
CREATE TRIGGER IF NOT EXISTS trg_rentals_no_overlap
BEFORE INSERT ON rentals
WHEN NEW.status IN ('Брондалған', 'Белсенді')
BEGIN
    SELECT RAISE(ABORT, 'Көлік бұл күндері бос емес')
    WHERE EXISTS (SELECT 1 FROM rentals r
                  WHERE r.car_id = NEW.car_id
                    AND r.status IN ('Брондалған', 'Белсенді')
                    AND NEW.start_date < r.end_date
                    AND NEW.end_date > r.start_date);
END;

-- Триггер 2: күндерін немесе көлігін өзгерткенде де қабаттасуды тексеру
CREATE TRIGGER IF NOT EXISTS trg_rentals_no_overlap_upd
BEFORE UPDATE OF car_id, start_date, end_date ON rentals
WHEN NEW.status IN ('Брондалған', 'Белсенді')
BEGIN
    SELECT RAISE(ABORT, 'Көлік бұл күндері бос емес')
    WHERE EXISTS (SELECT 1 FROM rentals r
                  WHERE r.car_id = NEW.car_id
                    AND r.rental_id <> NEW.rental_id
                    AND r.status IN ('Брондалған', 'Белсенді')
                    AND NEW.start_date < r.end_date
                    AND NEW.end_date > r.start_date);
END;

-- Триггер 3: «қара тізімдегі» клиентке жаңа шарт ресімдеуге болмайды
CREATE TRIGGER IF NOT EXISTS trg_rentals_blacklist
BEFORE INSERT ON rentals
BEGIN
    SELECT RAISE(ABORT, 'Клиент қара тізімде')
    WHERE (SELECT is_blacklisted FROM clients WHERE client_id = NEW.client_id) = 1;
END;

-- Триггер 4: көлікті клиентке бергенде оның күйі «Жалда» болады
CREATE TRIGGER IF NOT EXISTS trg_rentals_issue
AFTER UPDATE OF status ON rentals
WHEN NEW.status = 'Белсенді' AND OLD.status = 'Брондалған'
BEGIN
    UPDATE cars SET status = 'Жалда' WHERE car_id = NEW.car_id;
END;

-- Триггер 5: көлік қайтарылғанда — күйі, жүрісі және тұрған филиалы жаңарады
CREATE TRIGGER IF NOT EXISTS trg_rentals_return
AFTER UPDATE OF status ON rentals
WHEN NEW.status = 'Аяқталған' AND OLD.status = 'Белсенді'
BEGIN
    UPDATE cars
    SET status    = 'Қолжетімді',
        mileage   = MAX(mileage, COALESCE(NEW.end_mileage, mileage)),
        branch_id = NEW.return_branch_id
    WHERE car_id = NEW.car_id;
END;

-- Көрініс: әр шарттың құны, төленген сомасы және қалдығы
CREATE VIEW IF NOT EXISTS v_rental_cost AS
SELECT r.rental_id,
       r.client_id,
       r.car_id,
       r.status,
       r.start_date,
       COALESCE(r.actual_return_date, r.end_date) AS finish_date,
       CAST(julianday(r.end_date) - julianday(r.start_date) AS INTEGER) AS days,
       CAST(julianday(r.end_date) - julianday(r.start_date) AS INTEGER) * r.daily_rate AS base_cost,
       COALESCE((SELECT SUM(rs.price * rs.quantity) FROM rental_services rs
                 WHERE rs.rental_id = r.rental_id), 0) AS services_cost,
       COALESCE((SELECT SUM(p.amount) FROM penalties p
                 WHERE p.rental_id = r.rental_id), 0) AS penalties_cost,
       COALESCE((SELECT SUM(CASE pm.purpose WHEN 'Қайтарым' THEN -pm.amount ELSE pm.amount END)
                 FROM payments pm WHERE pm.rental_id = r.rental_id), 0) AS paid
FROM rentals r;

-- Көрініс: шарт бойынша толық сома және қарыз
CREATE VIEW IF NOT EXISTS v_rental_balance AS
SELECT c.*,
       CASE WHEN c.status = 'Күші жойылған' THEN 0
            ELSE c.base_cost + c.services_cost + c.penalties_cost END AS total,
       CASE WHEN c.status = 'Күші жойылған' THEN 0
            ELSE c.base_cost + c.services_cost + c.penalties_cost END - c.paid AS balance
FROM v_rental_cost c;
"""


# ---------------------------------------------------------------------------
# Қосылу және ажырату
# ---------------------------------------------------------------------------
def connect(path=None):
    """Деректер базасына қосылады (файл жоқ болса, SQLite оны құрады)."""
    conn = sqlite3.connect(str(path or DB_PATH))
    conn.execute("PRAGMA foreign_keys = ON")      # сыртқы кілттерді тексеру
    conn.row_factory = sqlite3.Row                # баған аты бойынша қол жеткізу
    return conn


def close(conn):
    """Деректер базасынан ажырату."""
    if conn is not None:
        conn.close()


def create_schema(conn):
    """Барлық кестелерді, индекстерді, триггерлерді және көріністерді құрады."""
    conn.executescript(SCHEMA_SQL)
    conn.commit()


# ---------------------------------------------------------------------------
# Аутентификация: PBKDF2-HMAC-SHA256, 100 000 итерация, 16 байттық тұз
# ---------------------------------------------------------------------------
def hash_password(password, salt=None):
    salt = salt or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS)
    return digest.hex(), salt


def check_password(password, password_hash, salt):
    return hmac.compare_digest(hash_password(password, salt)[0], password_hash)


def add_user(conn, username, password, role, client_id=None, employee_id=None):
    password_hash, salt = hash_password(password)
    cur = conn.execute("INSERT INTO users (username, password_hash, salt, role, client_id, employee_id) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (username, password_hash, salt, role, client_id, employee_id))
    return cur.lastrowid


def authenticate(conn, username, password):
    """Логин мен құпиясөз дұрыс болса, пайдаланушының жолын, әйтпесе None қайтарады."""
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None or not check_password(password, row["password_hash"], row["salt"]):
        return None
    return row


# ---------------------------------------------------------------------------
# Сенімділік: тұтастықты тексеру және резервтік көшірме
# ---------------------------------------------------------------------------
def integrity_report(conn):
    """(integrity_check нәтижесі, сыртқы кілт қателерінің саны)."""
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
    return integrity, len(fk_errors)


def backup_database(conn, folder):
    """Тұтастықты тексеріп, folder бумасына күні мен уақыты бар көшірме жасайды; файл жолын қайтарады."""
    report = integrity_report(conn)
    if report != ("ok", 0):
        raise RuntimeError(f"Тұтастық бұзылған: {report}")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"rental_{datetime.now():%Y%m%d_%H%M%S}.db"
    dst = sqlite3.connect(str(target))
    with dst:
        conn.backup(dst)
    dst.close()
    return target
