import threading
from flask import Flask
from config import PORT

app = Flask(__name__)


@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok", "service": "novamss-report-bot"}, 200


def _run():
    app.run(host="0.0.0.0", port=PORT, use_reloader=False)


def start_web_server_in_thread() -> None:
    t = threading.Thread(target=_run, daemon=True)
    t.start()
