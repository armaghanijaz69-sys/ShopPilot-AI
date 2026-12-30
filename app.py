import json, os, secrets, re, sqlite3
from datetime import date, timedelta
from flask import Flask, request, session, g, abort
from werkzeug.security import check_password_hash, generate_password_hash
from init_db import initialize, connect
from advisor import answer

online = os.environ.get("SHOPPILOT_ONLINE") == "1"
app = Flask(__name__, static_url_path="")
app.config.update(SESSION_COOKIE_SECURE=online, MAX_CONTENT_LENGTH=8192)
if online:
    initialize()


@app.get("/")
def home():
    return app.send_static_file("index.html")


app.config.update(
    SECRET_KEY=os.getenv("SHOPPILOT_SECRET") or secrets.token_hex(32),
    SESSION_COOKIE_NAME="shoppilot",
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
)


@app.get("/api/session")
def session_state():
    return {"authenticated": bool(g.user)}


rates = {"PKR": 1, "USD": 1 / 280, "AED": 1 / 76}


@app.before_request
def authorize():
    if request.endpoint in ("static", "home"):
        return
    g.db = connect()
    if request.method == "POST" and request.mimetype != "application/json":
        abort(415)
    if request.method == "POST" and not isinstance(request.json, dict):
        abort(400)
    if request.endpoint not in ("login", "register"):
        g.user = g.db.execute(
            "select * from users where id=? and version=?",
            (session.get("uid"), session.get("version")),
        ).fetchone()
        if not g.user and request.endpoint != "session_state":
            abort(401)
        g.guest = online and session.get("uid") == 1
        if g.guest and g.user:
            g.user = {**dict(g.user), **session.get("profile", {})}


@app.teardown_request
def close(error):
    if "db" in g:
        g.db.close()


@app.post("/api/register")
def register():
    d = request.json
    if not all(
        isinstance(d.get(k), str) for k in ("email", "name", "store", "password")
    ):
        return {"error": "Please complete all fields."}, 400
    name, store, email = (
        d["name"].strip(),
        d["store"].strip(),
        d["email"].strip().lower(),
    )
    if not (1 <= len(name) <= 36 and 1 <= len(store) <= 36):
        return {
            "error": "Enter a full name and store name (up to 36 characters each)."
        }, 400
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", email):
        return {"error": "Enter a valid email address."}, 400
    if not 8 <= len(d["password"]) <= 128 or not d["password"].strip():
        return {"error": "Choose a password with 8 to 128 characters."}, 400
    version = secrets.randbits(52) + 2
    try:
        with g.db:
            uid = g.db.execute(
                "insert into users(email,password,name,store,currency,prefs,version) values(?,?,?,?,'PKR',?,?)",
                (
                    email,
                    generate_password_hash(d["password"]),
                    name,
                    store,
                    json.dumps([True] * 6),
                    version,
                ),
            ).lastrowid
    except sqlite3.IntegrityError:
        return {"error": "This email is already registered. Log in instead."}, 409
    session.clear()
    session.update(uid=uid, version=version)
    return {"ok": True}, 201


@app.post("/api/login")
def login():
    data = request.json
    if not all(isinstance(data.get(k), str) for k in ("email", "password")):
        abort(400)
    user = g.db.execute(
        "select * from users where email=?", (data["email"].strip().lower(),)
    ).fetchone()
    if not user or not check_password_hash(user["password"], data["password"]):
        return {"error": "Incorrect email or password."}, 401
    session.clear()
    session.permanent = bool(data.get("remember"))
    session.update(uid=user["id"], version=user["version"])
    return {"ok": True}


@app.post("/api/logout")
def logout():
    session.clear()
    return {"ok": True}


def rows(sql):
    return [dict(r) for r in g.db.execute(sql)]


def records():
    products = rows("select * from products join inventory on product=id order by id")
    orders = rows(
        "select orders.*, sales.*, customers.customer from orders join sales on order_id=orders.id join customers on customers.id=buyer order by orders.id desc"
    )
    if g.user["id"] != 1 or g.guest:
        states = (
            session.get("reviews", {})
            if g.guest
            else {
                str(r["oid"]): r["status"]
                for r in g.db.execute(
                    "select * from reviews where uid=?", (g.user["id"],)
                )
            }
        )
        for order in orders:
            order["review"] = states.get(str(order["id"]), "Pending")
    anchor = date.fromisoformat(orders[0]["day"])
    for o in orders:
        o["age"] = (anchor - date.fromisoformat(o["day"])).days
        o["day"] = str(date.today() - timedelta(days=o["age"]))
        o["cost"] = products[o["product"]]["cost"] * o["qty"]
        o["profit"] = o["amount"] - sum(
            o[k] for k in ("cost", "marketing", "shipping", "returns")
        )
        signals = {
            "Address mismatch": 40 * o["mismatch"],
            "Rapid attempts": 40 * o["rapid"],
            "Large basket": 30 * (o["amount"] >= 18000),
            "Bulk quantity": 15 * (o["qty"] >= 4),
        }
        o["signals"] = [k for k, v in signals.items() if v]
        o["risk"] = min(100, 5 + sum(signals.values()))
    return products, orders


@app.get("/api/store")
def store():
    products, orders = records()
    u = {k: g.user[k] for k in ("name", "email", "currency", "store")}
    u["prefs"] = json.loads(g.user["prefs"])
    alerts = rows("select * from notifications order by id")
    if g.user["id"] != 1 or g.guest:
        states = (
            session.get("seen", {})
            if g.guest
            else {
                str(r["aid"]): r["seen"]
                for r in g.db.execute(
                    "select * from read_state where uid=?", (g.user["id"],)
                )
            }
        )
        for a in alerts:
            a["seen"] = states.get(str(a["id"]), False)
    return dict(
        user=u,
        products=products,
        orders=orders,
        alerts=alerts,
        rates=rates,
    )


@app.post("/api/orders/<int:oid>")
def review(oid):
    status = request.json.get("review")
    if status not in ("Manual verification", "Reviewed", "Pending"):
        abort(400)
    if not g.db.execute("select id from orders where id=?", (oid,)).fetchone():
        abort(404)
    if g.guest:
        states = session.get("reviews", {})
        if status == "Pending":
            states.pop(str(oid), None)
        else:
            states[str(oid)] = status
        if len(states) > 250:
            return {"error": "Demo limit reached. Register to save more."}, 400
        session["reviews"] = states
        return {"ok": True}
    with g.db:
        if g.user["id"] != 1:
            g.db.execute(
                "insert or replace into reviews values(?,?,?)",
                (g.user["id"], oid, status),
            )
            return {"ok": True}
        if not g.db.execute(
            "update orders set review=? where id=?", (status, oid)
        ).rowcount:
            abort(404)
    return {"ok": True}


@app.post("/api/alerts/<int:aid>")
def read(aid):
    seen = bool(request.json["seen"])
    if aid > 6:
        abort(404)
    if g.guest:
        states = session.get("seen", {})
        for i in ([aid] if aid else range(1, 7)):
            states[str(i)] = seen
        session["seen"] = states
        return {"ok": True}
    with g.db:
        if g.user["id"] != 1:
            g.db.execute(
                "insert or replace into read_state select ?,id,? from notifications where id=? or ?=0",
                (g.user["id"], seen, aid, aid),
            )
            return {"ok": True}
        g.db.execute(
            "update notifications set seen=? where id=? or ?=0",
            (bool(request.json["seen"]), aid, aid),
        )
    return {"ok": True}


@app.post("/api/settings")
def settings():
    d = request.json
    if (
        not all(isinstance(d.get(k), str) for k in ("name", "store", "currency"))
        or not isinstance(d.get("prefs"), list)
        or not all(type(x) is bool for x in d["prefs"])
    ):
        abort(400)
    if not (
        d["name"].strip()
        and d["store"].strip()
        and d["currency"] in rates
        and len(d["prefs"]) == 6
    ):
        return {"error": "Check your profile fields."}, 400
    if max(len(d["name"]), len(d["store"])) > 36:
        abort(400)
    if g.guest:
        if d.get("newPassword"):
            return {"error": "Register to manage your own password."}, 400
        session["profile"] = {
            "name": d["name"],
            "store": d["store"],
            "prefs": json.dumps(d["prefs"]),
            "currency": d["currency"],
        }
        return {"ok": True}
    with g.db:
        if d.get("newPassword"):
            if len(d["newPassword"]) < 8 or not check_password_hash(
                g.user["password"], d.get("current", "")
            ):
                return {
                    "error": "Check current password and use at least 8 characters for the new one."
                }, 400
            g.db.execute(
                "update users set password=?,version=version+1 where id=?",
                (generate_password_hash(d["newPassword"]), g.user["id"]),
            )
            session["version"] += 1
        g.db.execute(
            "update users set name=?,store=?,currency=?,prefs=? where id=?",
            (
                d["name"].strip(),
                d["store"].strip(),
                d["currency"],
                json.dumps(d["prefs"]),
                g.user["id"],
            ),
        )
    return {"ok": True}


@app.post("/api/ask")
def ask():
    currency = g.user["currency"]
    products, orders = records()
    if not isinstance(request.json.get("question"), str):
        abort(400)
    return {
        "answer": answer(
            request.json["question"],
            orders,
            products,
            lambda n: f"{currency} {n*rates[currency]:,.2f}",
        )
    }


if __name__ == "__main__":
    initialize()
    app.run(port=5000)
