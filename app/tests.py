"""25 автоматты тест: сұлба, триггерлер, шектеулер, бизнес-логика, есептер, қауіпсіздік, интерфейс.

Іске қосу:  python -m unittest -v tests
Интерфейс тестілері (24–25) веб-нұсқаны Playwright арқылы ашады; ол орнатылмаса, бұл екі тест өткізіліп жіберіледі.
"""
import functools
import http.server
import shutil
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

import db
import services as svc
from reports import REPORTS, run_report
from seed import TODAY, populate

FAR = ("2027-03-01", "2027-03-05")        # болашақтағы бос кезең: брондау тестілері үшін
DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"
TEMPLATE_DIR = None


def setUpModule():
    """Бастапқы деректер бір рет құрылады; әр тест оның жаңа көшірмесімен жұмыс істейді."""
    global TEMPLATE_DIR
    TEMPLATE_DIR = tempfile.mkdtemp()
    conn = db.connect(Path(TEMPLATE_DIR) / "template.db")
    db.create_schema(conn)
    populate(conn)
    db.close(conn)


def tearDownModule():
    shutil.rmtree(TEMPLATE_DIR, ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "test.db"
        shutil.copy(Path(TEMPLATE_DIR) / "template.db", path)
        self.conn = db.connect(path)

    def tearDown(self):
        db.close(self.conn)
        self.tmp.cleanup()

    def one(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()[0]

    def book(self, client=1, car=1, start=FAR[0], end=FAR[1], services=()):
        branch = self.one("SELECT branch_id FROM cars WHERE car_id = ?", (car,))
        return svc.create_booking(self.conn, client, car, start, end, branch, branch, services)


class SchemaTests(Base):
    def test_01_objects(self):
        """Сұлба: 11 кесте, 2 көрініс, 5 триггер, 5 индекс құрылды."""
        count = lambda t: self.one("SELECT COUNT(*) FROM sqlite_master WHERE type = ? "
                                   "AND name NOT LIKE 'sqlite_%'", (t,))
        self.assertEqual((count("table"), count("view"), count("trigger"), count("index")), (11, 2, 5, 5))

    def test_02_seed(self):
        """Бастапқы деректер: 20 көлік, 42 клиент, 600-ден астам шарт."""
        self.assertEqual(self.one("SELECT COUNT(*) FROM cars"), 20)
        self.assertEqual(self.one("SELECT COUNT(*) FROM clients"), 42)
        self.assertGreater(self.one("SELECT COUNT(*) FROM rentals"), 600)

    def test_03_integrity(self):
        """PRAGMA integrity_check = ok, сыртқы кілт қателері жоқ."""
        self.assertEqual(db.integrity_report(self.conn), ("ok", 0))


class TriggerTests(Base):
    def test_04_overlap_insert(self):
        """Триггер: бос емес көлікті қабаттасатын күнге брондауға болмайды."""
        self.book()
        with self.assertRaises(svc.RentalError):
            self.book(client=2, start="2027-03-04", end="2027-03-08")

    def test_05_overlap_update(self):
        """Триггер: брондаудың күнін басқа брондаумен қабаттастырып өзгертуге болмайды."""
        self.book()
        rid = self.book(client=2, start="2027-03-10", end="2027-03-12")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE rentals SET start_date = '2027-03-03' WHERE rental_id = ?", (rid,))

    def test_06_adjacent_allowed(self):
        """Шекаралық жағдай: бір брондау аяқталған күні келесісі басталуы мүмкін."""
        self.book()
        self.assertIsNotNone(self.book(client=2, start=FAR[1], end="2027-03-07"))

    def test_07_blacklist(self):
        """Триггер: қара тізімдегі клиентке шарт жасалмайды."""
        bad = self.one("SELECT client_id FROM clients WHERE is_blacklisted = 1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO rentals (client_id, car_id, pickup_branch_id, return_branch_id, "
                              "start_date, end_date, daily_rate) VALUES (?, 1, 1, 1, ?, ?, 15000)", (bad, *FAR))

    def test_08_issue_and_return_triggers(self):
        """Триггерлер: беру → көлік «Жалда»; қайтару → жүрісі мен филиалы жаңарады."""
        car = self.one("SELECT car_id FROM cars WHERE status = 'Қолжетімді' AND car_id NOT IN "
                       "(SELECT car_id FROM rentals WHERE status = 'Брондалған') LIMIT 1")
        km = self.one("SELECT mileage FROM cars WHERE car_id = ?", (car,))
        branch = self.one("SELECT branch_id FROM cars WHERE car_id = ?", (car,))
        other = 4 if branch != 4 else 1
        rid = svc.create_booking(self.conn, 1, car, FAR[0], FAR[1], branch, other)
        svc.issue_car(self.conn, rid)
        self.assertEqual(self.one("SELECT status FROM cars WHERE car_id = ?", (car,)), "Жалда")
        svc.return_car(self.conn, rid, FAR[1], km + 500)
        row = self.conn.execute("SELECT status, mileage, branch_id FROM cars WHERE car_id = ?", (car,)).fetchone()
        self.assertEqual(tuple(row), ("Қолжетімді", km + 500, other))


class ConstraintTests(Base):
    def test_09_check_dates(self):
        """CHECK: қайтару күні алу күнінен кейін болуы керек."""
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO rentals (client_id, car_id, pickup_branch_id, return_branch_id, "
                              "start_date, end_date, daily_rate) VALUES (1, 1, 1, 1, '2027-05-05', '2027-05-01', 1)")

    def test_10_check_iin(self):
        """CHECK: ЖСН тек 12 цифрдан тұрады."""
        for iin in ("12345", "12345678901A"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute("INSERT INTO clients (last_name, first_name, iin, birth_date, phone, license_no, "
                                  "license_date) VALUES ('Т', 'Т', ?, '1990-01-01', '1', ?, '2010-01-01')",
                                  (iin, "X" + iin))

    def test_11_composite_pk(self):
        """Құрама PRIMARY KEY: бір қызмет бір шартқа екі рет қосылмайды."""
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO rental_services SELECT rental_id, service_id, 1, price "
                              "FROM rental_services LIMIT 1")

    def test_12_fk_restrict_and_cascade(self):
        """FOREIGN KEY: шарттары бар көлік жойылмайды; шарт жойылса, қызметтері мен төлемдері жойылады."""
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM cars WHERE car_id = 1")
        rid = self.one("SELECT rental_id FROM rental_services LIMIT 1")
        self.conn.execute("DELETE FROM rentals WHERE rental_id = ?", (rid,))
        self.assertEqual(self.one("SELECT COUNT(*) FROM rental_services WHERE rental_id = ?", (rid,)), 0)
        self.assertEqual(self.one("SELECT COUNT(*) FROM payments WHERE rental_id = ?", (rid,)), 0)


class BusinessTests(Base):
    def test_13_quote(self):
        """Құн: 4 тәулік × 15 000 + навигатор 4 × 1 000 + әуежайға жеткізу 5 000 = 69 000 ₸."""
        q = svc.quote(self.conn, 1, FAR[0], FAR[1], [1, 5])
        self.assertEqual((q["days"], q["total"]), (4, 69000))

    def test_14_age_rule(self):
        """Ереже: 21 жасқа толмаған клиентке брондау жасалмайды."""
        young = self.one("SELECT client_id FROM clients WHERE license_no = 'KZ 900001'")
        with self.assertRaises(svc.RentalError):
            self.book(client=young)

    def test_15_atomic_booking(self):
        """Транзакция: триггер қатесінде шарт та, оның қызметтері де сақталмайды."""
        self.book()
        n = (self.one("SELECT COUNT(*) FROM rentals"), self.one("SELECT COUNT(*) FROM rental_services"))
        with self.assertRaises(svc.RentalError):
            self.book(client=3, services=[2, 4, 5])
        self.assertEqual(n, (self.one("SELECT COUNT(*) FROM rentals"),
                             self.one("SELECT COUNT(*) FROM rental_services")))

    def test_16_penalties(self):
        """Қайтару: 1 тәулік кешіктіру (×1,5 тариф) және лимиттен 200 км артық жүріс есептеледі."""
        car = self.one("SELECT car_id FROM cars WHERE status = 'Қолжетімді' AND class_id = 1 LIMIT 1")
        rid = self.book(car=car)
        svc.issue_car(self.conn, rid)
        start = self.one("SELECT start_mileage FROM rentals WHERE rental_id = ?", (rid,))
        pens = {k: a for k, _, a in svc.return_car(self.conn, rid, "2027-03-06", start + 5 * 300 + 200)}
        self.assertEqual(pens, {"Кешіктіру": 22500.0, "Лимиттен тыс жүріс": 10000.0})

    def test_17_cancel_refund(self):
        """Бас тарту: алдын ала төлем қайтарылады, қалдық 0 болады."""
        rid = self.book()
        svc.add_payment(self.conn, rid, 30000, "Карта", "Алдын ала төлем")
        self.assertEqual(svc.cancel_booking(self.conn, rid), 30000)
        self.assertEqual(svc.balance(self.conn, rid)["balance"], 0)

    def test_18_client_isolation(self):
        """Қауіпсіздік: клиент басқа клиенттің брондауынан бас тарта алмайды."""
        rid = self.book(client=1)
        with self.assertRaises(svc.RentalError):
            svc.cancel_booking(self.conn, rid, client_id=2)

    def test_19_availability(self):
        """Бос көліктерді іздеу брондалған көлікті тізімге қоспайды."""
        self.book(car=1)
        ids = [r["car_id"] for r in svc.find_available_cars(self.conn, "2027-03-02", "2027-03-03")]
        self.assertNotIn(1, ids)
        self.assertIn(2, ids)


class ReportTests(Base):
    def test_20_reports(self):
        """Барлық 9 есеп қатесіз орындалады."""
        self.assertEqual(len(REPORTS), 9)
        for name in REPORTS:
            run_report(self.conn, name, TODAY.isoformat())

    def test_21_view_consistency(self):
        """v_rental_balance көрінісіндегі төлемдер payments кестесімен сәйкес келеді."""
        paid = self.one("SELECT SUM(paid) FROM v_rental_balance")
        raw = self.one("SELECT SUM(CASE purpose WHEN 'Қайтарым' THEN -amount ELSE amount END) FROM payments")
        self.assertAlmostEqual(paid, raw, places=2)


class SecurityTests(Base):
    def test_22_auth(self):
        """Аутентификация және PBKDF2 хэш: құпиясөз ашық сақталмайды."""
        self.assertEqual(db.authenticate(self.conn, "admin", "Admin123")["role"], "manager")
        self.assertEqual(db.authenticate(self.conn, "client", "Client123")["role"], "client")
        self.assertIsNone(db.authenticate(self.conn, "client", "client123"))
        self.assertNotIn("Client123", self.one("SELECT GROUP_CONCAT(password_hash) FROM users"))

    def test_23_backup(self):
        """Резервтік көшірмедегі шарттар саны түпнұсқамен бірдей."""
        path = db.backup_database(self.conn, Path(self.tmp.name) / "b")
        copy = sqlite3.connect(path)
        self.assertEqual(copy.execute("SELECT COUNT(*) FROM rentals").fetchone()[0],
                         self.one("SELECT COUNT(*) FROM rentals"))
        copy.close()


# ---------------------------------------------------------------------------
# Интерфейс тестілері: веб-нұсқа (docs/) жергілікті серверден Playwright арқылы ашылады
# ---------------------------------------------------------------------------
try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright орнатылмаған")
class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass
        handler = functools.partial(Quiet, directory=str(DOCS_DIR))
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def login(self, username, password):
        page = self.browser.new_page()
        page.goto(f"http://127.0.0.1:{self.server.server_port}/")
        page.wait_for_selector("#loginForm", state="visible", timeout=30000)
        page.fill("#loginUser", username)
        page.fill("#loginPass", password)
        page.click("#loginForm button[type=submit]")
        page.wait_for_selector("#nav button", timeout=10000)
        return page

    def test_24_roles(self):
        """Клиентке тек 3 бет, менеджерге 8 бет көрсетіледі."""
        page = self.login("client", "Client123")
        self.assertEqual(page.locator("#nav button").count(), 3)
        page.close()
        page = self.login("admin", "Admin123")
        self.assertEqual(page.locator("#nav button").count(), 8)
        page.close()

    def test_25_my_rentals(self):
        """«Менің брондарым» бетінде тек кірген клиенттің шарттары бар."""
        conn = db.connect(DOCS_DIR / "rental.db")
        own = conn.execute("SELECT COUNT(*) FROM rentals WHERE client_id = 1").fetchone()[0]
        db.close(conn)
        page = self.login("client", "Client123")
        page.click("nav button[data-p=my]")
        page.wait_for_selector("#myTable tbody tr")
        self.assertEqual(page.locator("#myTable tbody tr").count(), own)
        page.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
