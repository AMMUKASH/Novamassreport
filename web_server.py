import threading
from flask import Flask, jsonify
from config import PORT

app = Flask(__name__)


@app.get("/")
@app.get("/health")
def health_check():
    return jsonify({"status": "ok"}), 200


def _run_flask():
    try:
        app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)
    except Exception:
        pass


def start_web_server_in_thread() -> None:
    thread = threading.Thread(target=_run_flask, daemon=True)
    thread.start()
