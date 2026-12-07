"""Менеджерге арналған 9 аналитикалық есеп: CTE, терезелік функциялар, HAVING, ішкі сұратымдар.

Есептердің SQL мәтіні reports.json файлында сақталады: оны Python модульдері де, веб-нұсқа да қолданады.
"""
import csv
import json
from pathlib import Path

REPORTS = {r["name"]: r["sql"] for r in
           json.loads(Path(__file__).with_name("reports.json").read_text(encoding="utf-8"))}


def run_report(conn, name, today="2026-10-08"):
    """Есепті орындайды: бағандар тізімін және жолдарды (баған аты бойынша оқылады) қайтарады."""
    cur = conn.execute(REPORTS[name], {"today": today})
    cols = [d[0] for d in cur.description]
    return cols, cur.fetchall()


def export_csv(conn, name, path, today="2026-10-08"):
    cols, rows = run_report(conn, name, today)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(cols)
        w.writerows(tuple(r) for r in rows)


if __name__ == "__main__":
    import db
    conn = db.connect()
    for name in REPORTS:
        cols, rows = run_report(conn, name)
        print(f"\n▶ {name} ({len(rows)} жол)")
        print("  " + " | ".join(cols))
        for r in rows[:5]:
            print("  " + " | ".join(str(v) for v in tuple(r)))
