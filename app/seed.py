"""Бастапқы деректер: «Жол Серік Прокат» ұйымы, 2026 ж. 5 қаңтар – 8 қазан аралығындағы прокат тарихы.

Әр көлік үшін жалдау кезеңдері алдымен модельденеді, содан кейін барлық оқиғалар (брондау, төлем, беру,
қайтару, бас тарту) күн ретімен services.py функциялары арқылы орындалады. Сондықтан әр шарт нақты
жүйедегідей триггерлер мен ережелерден өтеді. Іске қосу:  python seed.py  →  rental.db
"""
import random
import sqlite3
from datetime import date, timedelta

import db
import services as svc

TODAY = date(2026, 10, 8)          # есеп күні
START = date(2026, 1, 5)
HORIZON = date(2026, 10, 31)       # алдағы брондаулар осы күнге дейін

BRANCHES = [
    (1, "Астана — Әуежай", "Астана", "Нұрсұлтан Назарбаев халықаралық әуежайы, 1-терминал", "+7 7172 70 11 01"),
    (2, "Астана — Сол жағалау", "Астана", "Мәңгілік Ел даңғ., 37", "+7 7172 70 11 02"),
    (3, "Астана — Оң жағалау", "Астана", "Абай даңғ., 52", "+7 7172 70 11 03"),
    (4, "Алматы — Әуежай", "Алматы", "Алматы халықаралық әуежайы, Майлин к-сі, 2", "+7 727 270 11 04"),
]
# (id, атауы, тарифі, кепілақы, тәуліктік км лимиті, артық км бағасы)
CLASSES = [
    (1, "Эконом", 15000, 50000, 300, 50),
    (2, "Комфорт", 22000, 80000, 300, 70),
    (3, "Кроссовер", 28000, 100000, 300, 80),
    (4, "Минивэн", 35000, 120000, 350, 90),
    (5, "Бизнес", 55000, 200000, 250, 150),
]
# (нөмірі, маркасы, моделі, жылы, түсі, беріліс, орын, жүрісі, класы, филиалы)
CARS = [
    ("103 RNT 01", "Kia", "Rio", 2023, "Ақ", "Автомат", 5, 41200, 1, 1),
    ("118 RNT 01", "Chevrolet", "Cobalt", 2022, "Сұр", "Механика", 5, 58300, 1, 2),
    ("121 RNT 01", "Lada", "Vesta", 2023, "Көк", "Механика", 5, 36900, 1, 3),
    ("135 RNT 02", "Hyundai", "Accent", 2023, "Күміс", "Автомат", 5, 44700, 1, 4),
    ("142 RNT 01", "Kia", "Rio", 2024, "Қызыл", "Автомат", 5, 18800, 1, 2),
    ("201 RNT 01", "Toyota", "Camry", 2023, "Қара", "Автомат", 5, 52400, 2, 1),
    ("208 RNT 01", "Toyota", "Camry", 2024, "Ақ", "Автомат", 5, 23100, 2, 2),
    ("215 RNT 02", "Kia", "K5", 2023, "Сұр", "Автомат", 5, 39800, 2, 4),
    ("222 RNT 01", "Hyundai", "Sonata", 2022, "Көк", "Автомат", 5, 61500, 2, 3),
    ("304 RNT 02", "Kia", "Sportage", 2024, "Ақ", "Автомат", 5, 27600, 3, 4),
    ("311 RNT 01", "Hyundai", "Tucson", 2023, "Сұр", "Автомат", 5, 45200, 3, 1),
    ("318 RNT 01", "Toyota", "RAV4", 2023, "Қара", "Автомат", 5, 38700, 3, 2),
    ("325 RNT 01", "Chevrolet", "Tracker", 2024, "Қызыл", "Автомат", 5, 16400, 3, 3),
    ("332 RNT 02", "Haval", "Jolion", 2024, "Жасыл", "Автомат", 5, 21900, 3, 4),
    ("401 RNT 01", "Hyundai", "Staria", 2023, "Ақ", "Автомат", 9, 49800, 4, 1),
    ("408 RNT 02", "Kia", "Carnival", 2023, "Қара", "Автомат", 8, 42300, 4, 4),
    ("415 RNT 01", "Toyota", "Alphard", 2022, "Қара", "Автомат", 7, 57600, 4, 2),
    ("501 RNT 01", "Mercedes-Benz", "E 200", 2023, "Қара", "Автомат", 5, 31200, 5, 1),
    ("508 RNT 01", "BMW", "520i", 2023, "Сұр", "Автомат", 5, 27900, 5, 2),
    ("515 RNT 02", "Lexus", "ES 250", 2024, "Ақ", "Автомат", 5, 14300, 5, 4),
]
# (тегі, аты, ЖСН, туған күні, телефон, email, куәлік, куәлік күні, қара тізім)
CLIENTS = [
    ("Ермеков", "Дәулет", "880412300517", "1988-04-12", "+7 701 412 33 05", "d.yermekov@mail.kz", "KZ 112045", "2008-06-20", 0),
    ("Тәжибаева", "Гүлнұр", "920318400623", "1992-03-18", "+7 702 318 40 62", "gulnur.t@gmail.com", "KZ 128391", "2012-09-03", 0),
    ("Иманов", "Қайрат", "850725300418", "1985-07-25", "+7 705 725 30 41", "kairat.imanov@mail.ru", "KZ 104772", "2004-11-15", 0),
    ("Нұрпейісова", "Томирис", "990204401155", "1999-02-04", "+7 707 204 11 55", "tomiris.n@gmail.com", "KZ 156230", "2018-05-22", 0),
    ("Өтегенов", "Талғат", "870913300722", "1987-09-13", "+7 701 913 07 22", "talgat.otegen@mail.kz", "KZ 109944", "2006-10-01", 0),
    ("Ләззатова", "Гүлнұр", "950607400834", "1995-06-07", "+7 708 607 08 34", "lazzatova.g@mail.kz", "KZ 141876", "2015-07-14", 0),
    ("Рахымова", "Гүлнұр", "910122400945", "1991-01-22", "+7 747 122 09 45", "g.rakhymova@gmail.com", "KZ 125508", "2011-03-30", 0),
    ("Сәрсенбаев", "Ерлан", "830530301056", "1983-05-30", "+7 701 530 10 56", "erlan.sarsen@mail.kz", "KZ 101233", "2003-08-12", 0),
    ("Бекова", "Айгерім", "970811401167", "1997-08-11", "+7 705 811 11 67", "aigerim.bekova@gmail.com", "KZ 149912", "2017-04-25", 0),
    ("Құрманғали", "Нұрлан", "890302301278", "1989-03-02", "+7 702 302 12 78", "nurlan.k@mail.kz", "KZ 116784", "2009-12-07", 0),
    ("Жұмабаева", "Әсел", "940917401389", "1994-09-17", "+7 707 917 13 89", "asel.zhumabayeva@mail.ru", "KZ 137655", "2014-02-18", 0),
    ("Төлеуов", "Бауыржан", "860128301490", "1986-01-28", "+7 701 128 14 90", "b.toleuov@gmail.com", "KZ 106521", "2005-06-09", 0),
    ("Смағұлова", "Динара", "930705401501", "1993-07-05", "+7 708 705 15 01", "dinara.smagulova@mail.kz", "KZ 132870", "2013-09-27", 0),
    ("Әбенов", "Ғалым", "810914301612", "1981-09-14", "+7 701 914 16 12", "galym.abenov@mail.kz", "KZ 098344", "2001-05-16", 0),
    ("Қасымова", "Мөлдір", "980223401723", "1998-02-23", "+7 747 223 17 23", "moldir.kassymova@gmail.com", "KZ 153087", "2017-11-03", 0),
    ("Ахметов", "Серік", "840406301834", "1984-04-06", "+7 705 406 18 34", "serik.akhmetov@mail.ru", "KZ 102659", "2003-03-21", 0),
    ("Оспанова", "Жанар", "960119401945", "1996-01-19", "+7 702 119 19 45", "zhanar.ospanova@mail.kz", "KZ 144318", "2016-06-08", 0),
    ("Мұхамеджанов", "Асқар", "900827302056", "1990-08-27", "+7 701 827 20 56", "askar.mukhamed@gmail.com", "KZ 121940", "2010-10-19", 0),
    ("Байжанова", "Ақмарал", "920604402167", "1992-06-04", "+7 707 604 21 67", "akmaral.b@mail.kz", "KZ 130472", "2012-12-11", 0),
    ("Исаев", "Мирас", "000315502278", "2000-03-15", "+7 708 315 22 78", "miras.issayev@gmail.com", "KZ 158806", "2019-04-02", 0),
    ("Сейітқали", "Ержан", "870220302389", "1987-02-20", "+7 701 220 23 89", "yerzhan.s@mail.kz", "KZ 110257", "2007-07-30", 0),
    ("Нұрланова", "Камила", "990909402490", "1999-09-09", "+7 747 909 24 90", "kamila.nurlanova@mail.ru", "KZ 157341", "2018-10-15", 0),
    ("Тұрсынов", "Азамат", "880101302501", "1988-01-01", "+7 705 101 25 01", "azamat.tursynov@gmail.com", "KZ 113608", "2008-02-26", 0),
    ("Әлімжанова", "Сая", "950428402612", "1995-04-28", "+7 702 428 26 12", "saya.alimzhanova@mail.kz", "KZ 140995", "2015-08-13", 0),
    ("Жақсылықов", "Арман", "820711302723", "1982-07-11", "+7 701 711 27 23", "arman.zh@mail.kz", "KZ 099871", "2002-09-04", 0),
    ("Қайыргелдина", "Айжан", "970306402834", "1997-03-06", "+7 707 306 28 34", "aizhan.k@gmail.com", "KZ 148124", "2016-12-20", 0),
    ("Дүйсенов", "Тимур", "910519302945", "1991-05-19", "+7 708 519 29 45", "timur.duisenov@mail.ru", "KZ 126713", "2011-06-17", 0),
    ("Мамырова", "Эльмира", "860822403056", "1986-08-22", "+7 701 822 30 56", "elmira.mamyrova@mail.kz", "KZ 107390", "2006-04-05", 0),
    ("Ғабдуллин", "Нұржан", "930213303167", "1993-02-13", "+7 747 213 31 67", "nurzhan.g@gmail.com", "KZ 131568", "2013-05-29", 0),
    ("Сұлтанова", "Аружан", "980717403278", "1998-07-17", "+7 705 717 32 78", "aruzhan.s@mail.kz", "KZ 154452", "2018-01-23", 0),
    ("Бейсенов", "Даурен", "850308303389", "1985-03-08", "+7 702 308 33 89", "dauren.beisenov@mail.ru", "KZ 105186", "2005-02-14", 0),
    ("Кенжебаева", "Алия", "940125403490", "1994-01-25", "+7 701 125 34 90", "aliya.k@gmail.com", "KZ 136029", "2013-11-06", 0),
    ("Омаров", "Руслан", "890915303501", "1989-09-15", "+7 707 915 35 01", "ruslan.omarov@mail.kz", "KZ 118237", "2009-08-28", 0),
    ("Тоқтарова", "Мадина", "960430403612", "1996-04-30", "+7 708 430 36 12", "madina.toktarova@mail.kz", "KZ 145763", "2016-03-10", 0),
    ("Шәкенов", "Бақыт", "800626303723", "1980-06-26", "+7 701 626 37 23", "bakyt.shakenov@gmail.com", "KZ 097512", "2000-07-19", 0),
    ("Ыдырысова", "Гаухар", "920812403834", "1992-08-12", "+7 747 812 38 34", "gaukhar.y@mail.ru", "KZ 129645", "2012-04-02", 0),
    ("Нұрғалиев", "Ақжол", "970124303945", "1997-01-24", "+7 705 124 39 45", "akzhol.n@mail.kz", "KZ 147881", "2016-09-15", 0),
    ("Ержанова", "Інжу", "990611404056", "1999-06-11", "+7 702 611 40 56", "inzhu.yerzhanova@gmail.com", "KZ 157094", "2019-01-30", 0),
    ("Қалиев", "Ербол", "840919304167", "1984-09-19", "+7 701 919 41 67", "erbol.kaliyev@mail.kz", "KZ 103425", "2004-05-07", 0),
    ("Есенова", "Назерке", "950302404278", "1995-03-02", "+7 707 302 42 78", "nazerke.esenova@mail.kz", "KZ 139218", "2014-10-24", 0),
    # қара тізімдегі клиент (бұрын көлікті зақымдап, төлемеген)
    ("Жанұзақов", "Марат", "861204304389", "1986-12-04", "+7 708 204 43 89", "marat.zh@mail.ru", "KZ 108762", "2006-12-12", 1),
    # 21 жасқа толмаған клиент (ереже тексерісі үшін)
    ("Серікбай", "Алихан", "060815504490", "2006-08-15", "+7 747 815 44 90", "alikhan.serikbay@gmail.com", "KZ 900001", "2024-09-01", 0),
]
EMPLOYEES = [
    (1, "Абдрахманов Ерлан Серікұлы", "Филиал меңгерушісі", "+7 701 555 10 01", 1),
    (2, "Нұрмағамбетова Айнұр Болатқызы", "Прокат менеджері", "+7 701 555 10 02", 1),
    (3, "Сапаров Дидар Маратұлы", "Прокат менеджері", "+7 701 555 10 03", 2),
    (4, "Жүсіпова Алтынай Ерланқызы", "Прокат менеджері", "+7 701 555 10 04", 3),
    (5, "Ким Виктор Олегович", "Прокат менеджері", "+7 701 555 10 05", 4),
    (6, "Әшімова Самал Қанатқызы", "Аға менеджер", "+7 701 555 10 06", 4),
]
SERVICES = [
    (1, "Навигатор", 1000, "тәулігіне"),
    (2, "Балалар орындығы", 1500, "тәулігіне"),
    (3, "Қосымша жүргізуші", 2000, "тәулігіне"),
    (4, "Толық сақтандыру (КАСКО)", 4000, "тәулігіне"),
    (5, "Әуежайға жеткізу", 5000, "бір рет"),
    (6, "Басқа қалада қайтару", 30000, "бір рет"),
]
OTHER_CITY_SERVICE = 6


def insert_reference_data(conn):
    conn.executemany("INSERT INTO branches VALUES (?, ?, ?, ?, ?)", BRANCHES)
    conn.executemany("INSERT INTO car_classes VALUES (?, ?, ?, ?, ?, ?)", CLASSES)
    conn.executemany("""INSERT INTO cars (plate_no, brand, model, year, color, transmission, seats, mileage,
                                         class_id, branch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", CARS)
    conn.executemany("""INSERT INTO clients (last_name, first_name, iin, birth_date, phone, email, license_no,
                                            license_date, is_blacklisted, registered_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '2025-12-20')""", CLIENTS)
    conn.executemany("INSERT INTO employees VALUES (?, ?, ?, ?, ?)", EMPLOYEES)
    conn.executemany("INSERT INTO services VALUES (?, ?, ?, ?)", SERVICES)
    db.add_user(conn, "admin", "Admin123", "manager", employee_id=1)
    db.add_user(conn, "client", "Client123", "client", client_id=1)
    conn.commit()


def season(d):
    """Сұраныс коэффициенті: жазда жоғары, қыста төмен."""
    return {1: 0.55, 2: 0.6, 3: 0.7, 4: 0.8, 5: 0.95, 6: 1.15, 7: 1.3, 8: 1.25, 9: 0.95, 10: 0.8}.get(d.month, 0.7)


def plan_rentals(conn):
    """Әр көлік үшін жалдау кезеңдерін модельдейді (әлі деректер базасына жазылмайды)."""
    cars = conn.execute("""SELECT c.car_id, c.branch_id, c.class_id, b.city FROM cars c
                           JOIN branches b ON b.branch_id = c.branch_id ORDER BY c.car_id""").fetchall()
    cities = {b[0]: b[2] for b in BRANCHES}
    clients = [r[0] for r in conn.execute(
        "SELECT client_id FROM clients WHERE is_blacklisted = 0 AND license_no <> 'KZ 900001'")]
    weights = [6 if cid == 1 else (3 if cid <= 12 else 1) for cid in clients]
    plans = []
    for car in cars:
        branch = car["branch_id"]
        d = START + timedelta(days=random.randint(0, 4))
        min_created = START - timedelta(days=20)
        while d < HORIZON:
            gap = max(0, int(random.expovariate(season(d) * 0.23)))
            start = d + timedelta(days=gap)
            days = max(1, min(14, int(random.gauss(4.6, 2.4))))
            end = start + timedelta(days=days)
            if start >= HORIZON:
                break
            ret_branch = branch
            if random.random() < 0.12:
                ret_branch = random.choice([b[0] for b in BRANCHES if b[0] != branch])
            services = set()
            if random.random() < 0.27:
                services.add(4)
            for sid, p in ((1, 0.2), (2, 0.1), (3, 0.08), (5, 0.12)):
                if random.random() < p:
                    services.add(sid)
            if cities[ret_branch] != cities[branch]:
                services.add(OTHER_CITY_SERVICE)
            cancelled = random.random() < 0.085
            late = 0 if cancelled or random.random() > 0.095 else random.choice([1, 1, 1, 2, 3])
            created = max(start - timedelta(days=random.randint(1, 14)), min_created)
            if created >= start:
                start = created + timedelta(days=1)
                end = start + timedelta(days=days)
            cancel_on = created + timedelta(days=random.randint(0, max(0, (start - created).days - 1)))
            if cancel_on > TODAY:              # есеп күнінен кейінгі бас тарту әлі болған жоқ
                cancelled = False
                late = 0
            plans.append({
                "car_id": car["car_id"], "client_id": random.choices(clients, weights)[0],
                "start": start, "end": end, "pickup": branch, "return": ret_branch,
                "services": sorted(services), "created": created, "cancel_on": cancel_on,
                "cancelled": cancelled, "late": late, "class_id": car["class_id"],
                "employee": random.choice([e[0] for e in EMPLOYEES if e[4] == branch] or [1]),
                "km_day": random.gauss(210, 70), "over": random.random() < 0.1,
                "damage": random.random() < 0.03, "prepay": random.random() < 0.6,
                "debt": random.random() < 0.03,
            })
            if not cancelled:
                branch = ret_branch
                d = end + timedelta(days=late)
            else:                              # бас тартылған кезеңге жаңа брондау тек бас тартудан кейін
                d = start
                min_created = cancel_on + timedelta(days=1)
    return plans


def populate(conn):
    """Анықтамалықтарды енгізеді және прокат тарихын бизнес-логика арқылы модельдейді."""
    random.seed(2026)
    insert_reference_data(conn)
    plans = plan_rentals(conn)
    # Оқиғаларды күн ретімен жинау: (күн, реттілік, түрі, жоспар)
    events = []
    for p in plans:
        if p["created"] > TODAY:               # есеп күнінен кейін жасалатын брондаулар әлі жоқ
            continue
        events.append((p["created"], 0, "book", p))
        if p["cancelled"]:
            when = p["cancel_on"]
            if when <= TODAY:
                events.append((when, 1, "cancel", p))
            continue
        if p["start"] <= TODAY:
            events.append((p["start"], 3, "issue", p))
        ret = p["end"] + timedelta(days=p["late"])
        if ret <= TODAY and p["start"] <= TODAY:
            events.append((ret, 2, "return", p))
    events.sort(key=lambda e: (e[0], e[1], e[3]["car_id"]))

    for when, _, kind, p in events:
        day = when.isoformat()
        if kind == "book":
            p["rid"] = svc.create_booking(conn, p["client_id"], p["car_id"], p["start"].isoformat(),
                                          p["end"].isoformat(), p["pickup"], p["return"], p["services"],
                                          employee_id=p["employee"],
                                          created_at=f"{day} {random.randint(9, 19):02d}:{random.randint(0, 59):02d}:00")
            if p["prepay"]:
                q = svc.balance(conn, p["rid"])
                svc.add_payment(conn, p["rid"], round(q["total"] * random.choice([0.3, 0.5, 1.0]), -2),
                                random.choice(["Карта", "Карта", "Аударым"]), "Алдын ала төлем", day)
        elif kind == "cancel":
            svc.cancel_booking(conn, p["rid"], on_date=day)
        elif kind == "issue":
            svc.issue_car(conn, p["rid"])
        elif kind == "return":
            start_km = conn.execute("SELECT start_mileage FROM rentals WHERE rental_id = ?",
                                    (p["rid"],)).fetchone()[0]
            limit = CLASSES[p["class_id"] - 1][4]
            used_days = (p["end"] - p["start"]).days + p["late"]
            km = int(max(40, p["km_day"]) * used_days)
            if p["over"]:
                km = limit * used_days + random.randint(50, 400)
            damage = random.choice([30000, 45000, 60000, 90000, 150000]) if p["damage"] else 0
            svc.return_car(conn, p["rid"], day, start_km + km, damage, "Кузов зақымы" if damage else None)
            rest = svc.balance(conn, p["rid"])["balance"]
            if rest > 0:
                pay = rest if not p["debt"] else round(rest * random.choice([0, 0.3, 0.5]), -2)
                if pay > 0:
                    svc.add_payment(conn, p["rid"], pay, random.choice(["Карта", "Карта", "Қолма-қол", "Аударым"]),
                                    "Қорытынды төлем", day)
    conn.commit()


def build(path=None):
    path = path or db.DB_PATH
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    db.create_schema(conn)
    populate(conn)
    report = db.integrity_report(conn)
    dst = sqlite3.connect(str(path))
    with dst:
        conn.backup(dst)
    dst.execute("VACUUM")
    dst.close()
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("branches", "car_classes", "cars", "clients", "employees", "services", "rentals",
                        "rental_services", "payments", "penalties", "users")}
    status = dict(conn.execute("SELECT status, COUNT(*) FROM rentals GROUP BY status").fetchall())
    conn.close()
    return counts, status, report


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else db.DB_PATH
    counts, status, report = build(target)
    print("Деректер базасы құрылды:", target)
    for k, v in counts.items():
        print(f"  {k:<16}{v}")
    print("  шарттар күйі:", status)
    print("  тұтастық:", report)
