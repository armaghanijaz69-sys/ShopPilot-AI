import sqlite3, random, os
from datetime import date, timedelta
from pathlib import Path
from werkzeug.security import generate_password_hash

DB = Path(os.environ.get("SHOPPILOT_DB", Path(__file__).with_name("store.sqlite3")))


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("pragma foreign_keys=on")
    return db


def reset(db):
    db.execute(
        "update users set password=?, version=version+1 where id=1",
        (generate_password_hash("admin123"),),
    )


def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,name TEXT,store TEXT,currency TEXT,prefs TEXT,version INTEGER);
        CREATE TABLE IF NOT EXISTS reviews(uid INTEGER REFERENCES users,oid INTEGER REFERENCES orders,status TEXT,PRIMARY KEY(uid,oid));
        CREATE TABLE IF NOT EXISTS read_state(uid INTEGER REFERENCES users,aid INTEGER REFERENCES notifications,seen INTEGER,PRIMARY KEY(uid,aid));
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT,price INTEGER,cost INTEGER);
        CREATE TABLE IF NOT EXISTS inventory(product INTEGER PRIMARY KEY REFERENCES products, stock INTEGER);
        CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, customer TEXT);
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,day TEXT,buyer INTEGER REFERENCES customers,payment TEXT,mismatch INTEGER,rapid INTEGER,review TEXT);
        CREATE TABLE IF NOT EXISTS sales(order_id INTEGER PRIMARY KEY REFERENCES orders,product INTEGER REFERENCES products,qty INTEGER,amount INTEGER,marketing INTEGER,shipping INTEGER,returns INTEGER);
        CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY,category TEXT,title TEXT,page INTEGER,seen INTEGER DEFAULT 0);
        """)
        if db.execute("select count(*) from users").fetchone()[0]:
            return
        db.execute(
            """insert into users values(1,'admin@shoppilot.ai','','Ayesha Khan','Nova Goods','PKR','[true,true,true,true,true,true]',0)"""
        )
        reset(db)
        items = [
            ("Air Pro Earbuds", 5490, 2800, 54),
            ("Pulse Smartwatch", 8200, 4350, 142),
            ("Cloud Headphones", 6900, 3900, 28),
            ("Mini Speaker", 3450, 2050, 96),
            ("Travel Backpack", 4200, 2550, 110),
            ("USB-C Hub", 2990, 1780, 83),
        ]
        for i, (name, price, cost, stock) in enumerate(items):
            db.execute("insert into products values(?,?,?,?)", (i, name, price, cost))
            db.execute("insert into inventory values(?,?)", (i, stock))
        names = [
            "Ali Raza",
            "Sara Ahmed",
            "Hamza Shah",
            "Fatima Noor",
            "Hassan Ali",
            "Zara Malik",
            "Amna Tariq",
            "Saad Anwar",
            "Bilal Khan",
            "Hira Aslam",
            "Usman Mir",
            "Mariam Javed",
        ]
        db.executemany("insert into customers values(?,?)", enumerate(names))
        rng = random.Random(87)
        oid = 10400
        for ago in reversed(range(90)):
            count = int(
                (13 if ago >= 30 else 17) + rng.randint(-5, 5) - (5 if ago < 4 else 0)
            )
            for _ in range(count):
                oid += 1
                p = rng.choices(range(6), [31, 23, 18, 14, 9, 2 if ago < 7 else 6])[0]
                qty = rng.choices([1, 2, 4], [86, 11, 3])[0]
                amount = items[p][1] * qty
                mismatch = rng.random() < 0.087
                rapid = rng.random() < (0.29 if mismatch else 0.03)
                db.execute(
                    "insert into orders values(?,?,?,?,?,?,?)",
                    (
                        oid,
                        (date.today() - timedelta(days=ago)).isoformat(),
                        rng.randrange(len(names)),
                        rng.choice(
                            ["Card", "Cash on delivery", "Easypaisa", "JazzCash"]
                        ),
                        mismatch,
                        rapid,
                        "Pending",
                    ),
                )
                db.execute(
                    "insert into sales values(?,?,?,?,?,?,?)",
                    (
                        oid,
                        p,
                        qty,
                        amount,
                        int(amount * (0.16 if ago < 7 else 0.11)),
                        220 + qty * 45,
                        350 if rng.random() < 0.09 else 0,
                    ),
                )
        db.executemany(
            "insert into notifications(category,title,page) values(?,?,?)",
            [
                ("Low inventory", "Cloud Headphones have only 28 units left.", 3),
                ("Order risk", "Review orders with multiple risk signals.", 2),
                (
                    "Sales decline",
                    "Sales slowed in the last few days. Compare weekly revenue.",
                    1,
                ),
                ("Stock forecast", "Air Pro Earbuds may run out within a month.", 3),
                (
                    "Margin decrease",
                    "Ad spend rose to 16% of revenue this week. Check margins.",
                    4,
                ),
                (
                    "Opportunity",
                    "Test an earbuds and speaker bundle in the simulator.",
                    5,
                ),
            ],
        )


if __name__ == "__main__":
    import sys

    initialize()
    if "--reset-password" in sys.argv:
        with connect() as db:
            reset(db)
