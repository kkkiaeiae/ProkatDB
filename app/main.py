"""Қосымшаны жергілікті компьютерде іске қосу: docs/ бумасындағы веб-интерфейсті ашады.

PyCharm-да main.py файлын Run арқылы іске қосыңыз (немесе: python main.py).
Браузер өзі ашылады: http://127.0.0.1:8765/ . Тоқтату – Ctrl+C.
Веб-интерфейс docs/rental.db базасымен браузердің ішінде (sql.js) жұмыс істейді; бұл файлды жаңарту үшін
алдымен seed.py іске қосылады (python seed.py ../docs/rental.db).
"""
import functools
import http.server
import webbrowser
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
PORT = 8765


def main():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Жол Серік Прокат іске қосылды: {url}  (тоқтату – Ctrl+C)")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
