import markdown
import os
import random
import sqlite3
import werkzeug.exceptions

from flask import Flask
from flask import g, jsonify, render_template, request
from functools import wraps
from justhtml import JustHTML
from markupsafe import Markup
from typing import Any
from werkzeug.exceptions import HTTPException


app = Flask(__name__)
app.json.sort_keys = False


DATABASE = os.environ.get("SQLITE_DB_PATH")
if not DATABASE:
    DATABASE = "db.sqlite"

APP_VERSION = os.environ.get("APP_VERSION")
if not APP_VERSION:
    APP_VERSION = "0.0.0"


def api_auth(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = request.headers.get("x-access-token")
        if not token or token != os.environ.get("X_ACCESS_TOKEN"):
            raise werkzeug.exceptions.Unauthorized

        return f(*args, **kwargs)
    return decorated_function


def db_rows_as_dicts(cursor, row) -> dict[str, Any]:
    return dict((cursor.description[idx][0], value)
                for idx, value in enumerate(row))


def db_get() -> sqlite3.Connection:
    db = getattr(g, "_database", None)

    if db is None:
        db = g._database = sqlite3.connect(DATABASE)

    db.row_factory = db_rows_as_dicts

    return db


def db_init():
    with app.app_context():
        db = db_get()

        with app.open_resource("schema.sql", mode="r") as f:
            db.cursor().executescript(f.read())

        db.commit()


def db_query(query, args=(), one=False) -> list[dict[str, Any]] | dict[str, Any] | None:
    cur = db_get().execute(query, args)
    rv = cur.fetchall()
    cur.close()

    return (rv[0] if rv else None) if one else rv


def db_execute(statement, args=()):
    db = db_get()
    cur = db.execute(statement, args)
    rv = cur.fetchall()

    db.commit()

    return rv[0] if rv else None


def db_executemany(statement, args=()):
    db = db_get()
    cur = db.executemany(statement, args)
    db.commit()


def render_markdown(md):
    rendered_md = markdown.markdown(md, extensions=["markdown.extensions.extra", "markdown.extensions.toc"])
    content = JustHTML(rendered_md, fragment=True).to_html()

    return Markup(content)


@app.teardown_appcontext
def close_connection(e):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()


@app.context_processor
def inject_version():
    return dict(version=APP_VERSION)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/participant/<participant_id>")
def entry(participant_id):
    participant = db_query("SELECT * FROM participants WHERE id = ?", [participant_id], True)
    matched_participant = db_query("SELECT * FROM participants WHERE id = ?", [participant["matched_participant_id"]], True)
    pool = db_query("SELECT * FROM pools WHERE id = ?", [participant["pool_id"]], True)

    matched_participant_details = None
    if matched_participant:
        matched_participant_details = render_markdown(matched_participant["details"])

    return render_template(
        "participant.html",
        participant=participant,
        matched_participant=matched_participant,
        matched_participant_details=matched_participant_details,
        pool=pool)


@app.post("/api/init-db")
@api_auth
def api_init_db():
    db_init()
    return jsonify({ "result": "ok" }), 200


@app.get("/api/pools")
@api_auth
def api_get_pools():
    pools = db_query("SELECT * FROM pools")
    return jsonify(pools), 200


@app.post("/api/pools")
@api_auth
def api_add_pool():
    pool_data = request.json
    pool_id = db_execute("INSERT INTO pools (name) VALUES (?) RETURNING id", [pool_data["name"]])

    if not pool_id:
        return jsonify({ "result": "failure" }), 500

    return jsonify({ "result": "ok", "pool_id": pool_id["id"] }), 200


@app.delete("/api/pools/<pool_id>")
@api_auth
def api_delete_pool(pool_id):
    db_execute("DELETE FROM pools WHERE id = ?", [pool_id])
    return jsonify({ "result": "ok" }), 200


@app.get("/api/pools/<pool_id>/participants")
@api_auth
def api_get_participants(pool_id):
    participants = db_query("SELECT * FROM participants WHERE pool_id = ?", [pool_id])
    return jsonify(participants), 200


@app.get("/api/pools/<pool_id>/participants/links")
@api_auth
def api_get_participants_links(pool_id):
    participants = db_query("SELECT * FROM participants WHERE pool_id = ?", [pool_id])

    if not participants or type(participants) is not list or len(participants) == 0:
        return jsonify({ "result": "no participants yet" }), 400

    participants_links = []
    for participant in participants:
        participants_links.append({
            "name": participant["name"],
            "link": f"{request.host_url}participant/{participant["id"]}"
        })

    return jsonify(participants_links), 200


@app.post("/api/pools/<pool_id>/participants")
@api_auth
def api_add_participants(pool_id):
    participants_data = request.json

    participants_values = []
    for participant in participants_data:
        participants_values.append((
            pool_id,
            participant["name"],
            participant["details"]
        ))

    db_executemany("INSERT INTO participants (pool_id, name, details) VALUES (?, ?, ?)", participants_values)
    participant_ids = db_query("SELECT id FROM participants WHERE pool_id = ?", [pool_id])

    if not participant_ids or type(participant_ids) is not list or len(participant_ids) != len(participants_data):
        return jsonify({ "result": "failure" })

    return jsonify({ "result": "ok", "participant_ids": [x["id"] for x in participant_ids] }), 200


@app.delete("/api/participants/<participant_id>")
@api_auth
def api_delete_participant(participant_id):
    db_execute("DELETE FROM participants WHERE id = ?", [participant_id])
    return jsonify({ "result": "ok" }), 200


@app.post("/api/pools/<pool_id>/shuffle")
@api_auth
def api_shuffle_pool(pool_id):
    participants = db_query("SELECT id FROM participants WHERE pool_id = ?", [pool_id])

    if participants is None or type(participants) is not list or len(participants) == 0:
        return jsonify({ "result": "failure", "message": "no participants yet" }), 400

    random.shuffle(participants)

    matches = []
    for i in range(len(participants)):
        matches.append((participants[i]["id"], participants[(i + 1) % len(participants)]["id"]))

    db_executemany("UPDATE participants SET matched_participant_id = ? WHERE id = ?", matches)

    return jsonify({ "result": "ok" }), 200


@app.errorhandler(HTTPException)
def http_error_handler(error):
    if request.path.startswith("/api"):
        return jsonify({ "result": error.name, "description": error.description }), error.code

    return render_template(
        "error.html",
        error_code=error.code,
        error_name=error.name,
        error_description=error.description), error.code


def create_app():
    return app


if __name__ == "__main__":
    app.run()
