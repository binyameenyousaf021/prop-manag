import os, sqlite3, hashlib, shutil, csv, io
from datetime import datetime, date, timedelta
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify, send_file, g)
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT

app = Flask(__name__)
app.secret_key = "pm_secret_key_2025"

# ── Database ──────────────────────────────────────────────────────────────────
DB_PATH = os.path.join(os.path.dirname(__file__), "property_manager.db")

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db: db.close()

def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rv = cur.fetchall()
    return (rv[0] if rv else None) if one else rv

def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid

def hash_password(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

# ── Init DB ───────────────────────────────────────────────────────────────────
def init_db():
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
CREATE TABLE IF NOT EXISTS Users (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    Username TEXT NOT NULL UNIQUE,
    PasswordHash TEXT NOT NULL,
    Role TEXT NOT NULL CHECK(Role IN ('Admin','DataCollector','Viewer')),
    IsActive INTEGER NOT NULL DEFAULT 1,
    CreatedAt TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS Buildings (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    Name TEXT NOT NULL,
    Address TEXT NOT NULL DEFAULT '',
    TotalShops INTEGER NOT NULL DEFAULT 0,
    CreatedAt TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS Shops (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    BuildingId INTEGER NOT NULL,
    ShopNumber TEXT NOT NULL,
    Floor TEXT NOT NULL DEFAULT 'Ground',
    AreaSqft REAL NOT NULL DEFAULT 0,
    MonthlyRent REAL NOT NULL DEFAULT 0,
    Status TEXT NOT NULL DEFAULT 'Vacant' CHECK(Status IN ('Occupied','Vacant')),
    CreatedAt TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (BuildingId) REFERENCES Buildings(Id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS Tenants (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    Name TEXT NOT NULL,
    Phone TEXT NOT NULL,
    Email TEXT,
    CNIC TEXT,
    JoiningDate TEXT NOT NULL,
    ShopId INTEGER,
    IsActive INTEGER NOT NULL DEFAULT 1,
    CreatedAt TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (ShopId) REFERENCES Shops(Id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS RentTransactions (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    ShopId INTEGER NOT NULL,
    TenantId INTEGER NOT NULL,
    Month INTEGER NOT NULL CHECK(Month BETWEEN 1 AND 12),
    Year INTEGER NOT NULL,
    DueDate TEXT NOT NULL,
    PaidDate TEXT,
    AmountDue REAL NOT NULL DEFAULT 0,
    AmountPaid REAL NOT NULL DEFAULT 0,
    Status TEXT NOT NULL DEFAULT 'Unpaid' CHECK(Status IN ('Paid','Partial','Unpaid')),
    Notes TEXT,
    CreatedAt TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (ShopId) REFERENCES Shops(Id) ON DELETE CASCADE,
    FOREIGN KEY (TenantId) REFERENCES Tenants(Id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS Alerts (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    Message TEXT NOT NULL,
    AlertDate TEXT NOT NULL DEFAULT (datetime('now')),
    IsResolved INTEGER NOT NULL DEFAULT 0,
    ResolvedAt TEXT
);
CREATE TABLE IF NOT EXISTS Settings (
    Key TEXT PRIMARY KEY,
    Value TEXT NOT NULL
);
""")
    db.commit()

    # Seed
    count = db.execute("SELECT COUNT(*) FROM Users").fetchone()[0]
    if count == 0:
        db.execute("INSERT INTO Users (Username,PasswordHash,Role) VALUES (?,?,?)", ("admin", hash_password("admin123"), "Admin"))
        db.execute("INSERT INTO Users (Username,PasswordHash,Role) VALUES (?,?,?)", ("collector", hash_password("collector123"), "DataCollector"))
        db.execute("INSERT INTO Users (Username,PasswordHash,Role) VALUES (?,?,?)", ("viewer", hash_password("viewer123"), "Viewer"))

        db.execute("INSERT INTO Buildings (Name,Address,TotalShops) VALUES (?,?,?)", ("Al-Rehman Plaza", "Main Boulevard, Gulberg III, Lahore", 6))
        db.execute("INSERT INTO Buildings (Name,Address,TotalShops) VALUES (?,?,?)", ("City Trade Center", "Mall Road, Anarkali, Lahore", 4))
        db.commit()

        b1 = db.execute("SELECT Id FROM Buildings WHERE Name='Al-Rehman Plaza'").fetchone()[0]
        b2 = db.execute("SELECT Id FROM Buildings WHERE Name='City Trade Center'").fetchone()[0]

        shops_data = [
            (b1,'G-01','Ground',450,25000,'Occupied'),(b1,'G-02','Ground',380,22000,'Occupied'),
            (b1,'1-01','First',500,18000,'Occupied'),(b1,'1-02','First',500,18000,'Vacant'),
            (b1,'B-01','Basement',600,15000,'Occupied'),(b1,'B-02','Basement',600,15000,'Vacant'),
            (b2,'G-01','Ground',350,30000,'Occupied'),(b2,'G-02','Ground',350,30000,'Occupied'),
            (b2,'1-01','First',400,20000,'Vacant'),(b2,'1-02','First',400,20000,'Vacant'),
        ]
        db.executemany("INSERT INTO Shops (BuildingId,ShopNumber,Floor,AreaSqft,MonthlyRent,Status) VALUES (?,?,?,?,?,?)", shops_data)
        db.commit()

        shops = [r[0] for r in db.execute("SELECT Id FROM Shops ORDER BY Id").fetchall()]
        sh1,sh2,sh3,sh5,sh7,sh8 = shops[0],shops[1],shops[2],shops[4],shops[6],shops[7]

        tenants_data = [
            ('Muhammad Asif Khan','0300-1234567','asif@email.com','35202-1234567-1','2023-01-01',sh1),
            ('Tariq Mehmood','0321-9876543','tariq@email.com','35202-9876543-2','2023-03-15',sh2),
            ('Ahmed Raza','0333-5556677','ahmed@email.com','35202-5556677-3','2023-06-01',sh3),
            ('Bilal Electronics','0312-1112233','bilal@email.com','35202-1112233-4','2024-01-01',sh5),
            ('City Pharmacy','0345-7778899','pharmacy@email.com','35202-7778899-5','2023-09-01',sh7),
            ('Saleem General Store','0301-4445566','saleem@email.com','35202-4445566-6','2024-02-01',sh8),
        ]
        db.executemany("INSERT INTO Tenants (Name,Phone,Email,CNIC,JoiningDate,ShopId,IsActive) VALUES (?,?,?,?,?,?,1)", tenants_data)
        db.commit()

        tenants = [r[0] for r in db.execute("SELECT Id FROM Tenants ORDER BY Id").fetchall()]
        t1,t2,t3,t4,t5,t6 = tenants[0],tenants[1],tenants[2],tenants[3],tenants[4],tenants[5]

        txns = [
            (sh1,t1,1,2025,'2025-01-05','2025-01-04',25000,25000,'Paid'),
            (sh1,t1,2,2025,'2025-02-05','2025-02-06',25000,25000,'Paid'),
            (sh1,t1,3,2025,'2025-03-05','2025-03-07',25000,25000,'Paid'),
            (sh1,t1,4,2025,'2025-04-05','2025-04-10',25000,25000,'Paid'),
            (sh1,t1,5,2025,'2025-05-05',None,25000,0,'Unpaid'),
            (sh2,t2,1,2025,'2025-01-05','2025-01-05',22000,22000,'Paid'),
            (sh2,t2,2,2025,'2025-02-05','2025-02-08',22000,22000,'Paid'),
            (sh2,t2,3,2025,'2025-03-05','2025-03-12',22000,22000,'Paid'),
            (sh2,t2,4,2025,'2025-04-05',None,22000,10000,'Partial'),
            (sh2,t2,5,2025,'2025-05-05',None,22000,0,'Unpaid'),
            (sh3,t3,1,2025,'2025-01-05','2025-01-10',18000,18000,'Paid'),
            (sh3,t3,2,2025,'2025-02-05',None,18000,0,'Unpaid'),
            (sh3,t3,3,2025,'2025-03-05',None,18000,0,'Unpaid'),
            (sh3,t3,4,2025,'2025-04-05',None,18000,0,'Unpaid'),
            (sh3,t3,5,2025,'2025-05-05',None,18000,0,'Unpaid'),
            (sh5,t4,2,2025,'2025-02-05','2025-02-05',15000,15000,'Paid'),
            (sh5,t4,3,2025,'2025-03-05','2025-03-04',15000,15000,'Paid'),
            (sh5,t4,4,2025,'2025-04-05','2025-04-06',15000,15000,'Paid'),
            (sh5,t4,5,2025,'2025-05-05',None,15000,0,'Unpaid'),
            (sh7,t5,1,2025,'2025-01-05','2025-01-03',30000,30000,'Paid'),
            (sh7,t5,2,2025,'2025-02-05','2025-02-04',30000,30000,'Paid'),
            (sh7,t5,3,2025,'2025-03-05','2025-03-05',30000,30000,'Paid'),
            (sh7,t5,4,2025,'2025-04-05','2025-04-03',30000,30000,'Paid'),
            (sh7,t5,5,2025,'2025-05-05',None,30000,15000,'Partial'),
            (sh8,t6,2,2025,'2025-02-05','2025-02-10',30000,30000,'Paid'),
            (sh8,t6,3,2025,'2025-03-05','2025-03-11',30000,30000,'Paid'),
            (sh8,t6,4,2025,'2025-04-05',None,30000,0,'Unpaid'),
            (sh8,t6,5,2025,'2025-05-05',None,30000,0,'Unpaid'),
        ]
        db.executemany("INSERT INTO RentTransactions (ShopId,TenantId,Month,Year,DueDate,PaidDate,AmountDue,AmountPaid,Status) VALUES (?,?,?,?,?,?,?,?,?)", txns)
        db.execute("INSERT OR IGNORE INTO Settings(Key,Value) VALUES ('RentDueDay','5')")
        db.execute("INSERT OR IGNORE INTO Settings(Key,Value) VALUES ('Currency','PKR')")
        db.commit()

    db.close()

# ── Auth helpers ───────────────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("role") != "Admin":
            flash("Access denied.", "error")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated

def can_write():
    return session.get("role") in ("Admin", "DataCollector")

def can_delete():
    return session.get("role") == "Admin"

@app.context_processor
def inject_globals():
    return dict(
        can_write=can_write(),
        can_delete=can_delete(),
        current_user=session.get("username", ""),
        current_role=session.get("role", ""),
        month_name=lambda m: datetime(2000, int(m), 1).strftime("%B") if m else "",
        now=datetime.now()
    )

# ── AUTH ──────────────────────────────────────────────────────────────────────
@app.route("/", methods=["GET","POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        user = query("SELECT * FROM Users WHERE Username=? AND PasswordHash=? AND IsActive=1",
                     (username, hash_password(password)), one=True)
        if user:
            session["user_id"] = user["Id"]
            session["username"] = user["Username"]
            session["role"] = user["Role"]
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ── DASHBOARD ─────────────────────────────────────────────────────────────────
@app.route("/dashboard")
@login_required
def dashboard():
    now = datetime.now()
    stats = {
        "total_buildings": query("SELECT COUNT(*) FROM Buildings", one=True)[0],
        "total_shops": query("SELECT COUNT(*) FROM Shops", one=True)[0],
        "occupied_shops": query("SELECT COUNT(*) FROM Shops WHERE Status='Occupied'", one=True)[0],
        "vacant_shops": query("SELECT COUNT(*) FROM Shops WHERE Status='Vacant'", one=True)[0],
        "total_monthly_rent": query("SELECT COALESCE(SUM(MonthlyRent),0) FROM Shops WHERE Status='Occupied'", one=True)[0],
        "total_pending": query("SELECT COALESCE(SUM(AmountDue-AmountPaid),0) FROM RentTransactions WHERE Status!='Paid'", one=True)[0],
        "this_month_collected": query("SELECT COALESCE(SUM(AmountPaid),0) FROM RentTransactions WHERE Month=? AND Year=?", (now.month, now.year), one=True)[0],
        "this_month_due": query("SELECT COALESCE(SUM(AmountDue),0) FROM RentTransactions WHERE Month=? AND Year=?", (now.month, now.year), one=True)[0],
    }
    stats["collection_rate"] = round(stats["this_month_collected"] / stats["this_month_due"] * 100, 1) if stats["this_month_due"] > 0 else 0

    # Monthly trend (last 6 months)
    trend = []
    for i in range(5, -1, -1):
        d = datetime(now.year, now.month, 1)
        month_offset = now.month - i - 1
        yr = now.year + month_offset // 12
        mo = month_offset % 12 + 1
        if now.month - i < 1:
            yr = now.year - 1
            mo = 12 + (now.month - i)
        collected = query("SELECT COALESCE(SUM(AmountPaid),0) FROM RentTransactions WHERE Month=? AND Year=?", (mo, yr), one=True)[0]
        due = query("SELECT COALESCE(SUM(AmountDue),0) FROM RentTransactions WHERE Month=? AND Year=?", (mo, yr), one=True)[0]
        trend.append({"label": datetime(yr, mo, 1).strftime("%b"), "collected": collected, "due": due})

    # Building chart
    building_chart = query("""
        SELECT b.Name as name, COALESCE(SUM(rt.AmountPaid),0) as amount
        FROM Buildings b
        LEFT JOIN Shops s ON s.BuildingId=b.Id
        LEFT JOIN RentTransactions rt ON rt.ShopId=s.Id AND rt.Month=? AND rt.Year=?
        GROUP BY b.Id,b.Name ORDER BY amount DESC""", (now.month, now.year))

    # Top defaulters
    defaulters = query("""
        SELECT t.Name as tenant_name, s.ShopNumber as shop_number, b.Name as building,
               COALESCE(SUM(rt.AmountDue-rt.AmountPaid),0) as pending_dues
        FROM Tenants t
        JOIN Shops s ON s.Id=t.ShopId
        JOIN Buildings b ON b.Id=s.BuildingId
        LEFT JOIN RentTransactions rt ON rt.TenantId=t.Id AND rt.Status!='Paid'
        WHERE t.IsActive=1
        GROUP BY t.Id,t.Name,s.ShopNumber,b.Name
        HAVING pending_dues>0
        ORDER BY pending_dues DESC LIMIT 5""")

    # Alerts
    generate_alerts()
    alerts = query("SELECT * FROM Alerts WHERE IsResolved=0 ORDER BY AlertDate DESC")

    return render_template("dashboard.html", stats=stats, trend=trend,
                           building_chart=building_chart, defaulters=defaulters,
                           alerts=alerts, today=now.strftime("%A, %B %d, %Y"))

def generate_alerts():
    now = datetime.now()
    due_day = int(query("SELECT Value FROM Settings WHERE Key='RentDueDay'", one=True)[0] or 5)
    due_day = min(due_day, 28)
    due_date = datetime(now.year, now.month, due_day)
    if now < due_date:
        return
    unpaid = query("""
        SELECT t.Name as TenantName, s.ShopNumber, b.Name as BuildingName
        FROM Shops s JOIN Tenants t ON t.ShopId=s.Id AND t.IsActive=1
        JOIN Buildings b ON b.Id=s.BuildingId
        WHERE s.Status='Occupied'
        AND NOT EXISTS (
            SELECT 1 FROM RentTransactions rt
            WHERE rt.ShopId=s.Id AND rt.Month=? AND rt.Year=? AND rt.Status='Paid'
        )""", (now.month, now.year))
    for row in unpaid:
        msg = f"Rent due: {row['TenantName']} | {row['BuildingName']} - Shop {row['ShopNumber']} | {now.strftime('%B %Y')}"
        exists = query("SELECT COUNT(*) FROM Alerts WHERE Message=? AND IsResolved=0", (msg,), one=True)[0]
        if not exists:
            execute("INSERT INTO Alerts (Message) VALUES (?)", (msg,))

@app.route("/alert/resolve/<int:alert_id>", methods=["POST"])
@login_required
def resolve_alert(alert_id):
    execute("UPDATE Alerts SET IsResolved=1, ResolvedAt=datetime('now') WHERE Id=?", (alert_id,))
    return jsonify({"ok": True})

# ── BUILDINGS ─────────────────────────────────────────────────────────────────
@app.route("/buildings")
@login_required
def buildings():
    rows = query("""
        SELECT b.*,
            (SELECT COUNT(*) FROM Shops WHERE BuildingId=b.Id AND Status='Occupied') as occupied_shops,
            (SELECT COUNT(*) FROM Shops WHERE BuildingId=b.Id AND Status='Vacant') as vacant_shops,
            (SELECT COALESCE(SUM(MonthlyRent),0) FROM Shops WHERE BuildingId=b.Id AND Status='Occupied') as total_rent,
            (SELECT COALESCE(SUM(AmountDue-AmountPaid),0) FROM RentTransactions rt JOIN Shops s ON s.Id=rt.ShopId WHERE s.BuildingId=b.Id AND rt.Status!='Paid') as pending_dues
        FROM Buildings b ORDER BY b.Name""")
    return render_template("buildings.html", buildings=rows)

@app.route("/buildings/save", methods=["POST"])
@login_required
def building_save():
    if not can_write():
        flash("Permission denied.", "error")
        return redirect(url_for("buildings"))
    bid = request.form.get("id", "0")
    name = request.form["name"].strip()
    address = request.form.get("address", "").strip()
    total_shops = int(request.form.get("total_shops", 0))
    if not name:
        flash("Building name is required.", "error")
        return redirect(url_for("buildings"))
    if bid == "0":
        execute("INSERT INTO Buildings (Name,Address,TotalShops) VALUES (?,?,?)", (name, address, total_shops))
        flash("Building added successfully.", "success")
    else:
        execute("UPDATE Buildings SET Name=?,Address=?,TotalShops=? WHERE Id=?", (name, address, total_shops, bid))
        flash("Building updated successfully.", "success")
    return redirect(url_for("buildings"))

@app.route("/buildings/delete/<int:bid>", methods=["POST"])
@login_required
def building_delete(bid):
    if not can_delete():
        flash("Permission denied.", "error")
        return redirect(url_for("buildings"))
    execute("DELETE FROM Buildings WHERE Id=?", (bid,))
    flash("Building deleted.", "success")
    return redirect(url_for("buildings"))

# ── SHOPS ─────────────────────────────────────────────────────────────────────
@app.route("/shops")
@login_required
def shops():
    building_filter = request.args.get("building_id", "")
    if building_filter:
        rows = query("""SELECT s.*, b.Name as building_name, t.Name as tenant_name
            FROM Shops s LEFT JOIN Buildings b ON b.Id=s.BuildingId
            LEFT JOIN Tenants t ON t.ShopId=s.Id AND t.IsActive=1
            WHERE s.BuildingId=? ORDER BY b.Name, s.ShopNumber""", (building_filter,))
    else:
        rows = query("""SELECT s.*, b.Name as building_name, t.Name as tenant_name
            FROM Shops s LEFT JOIN Buildings b ON b.Id=s.BuildingId
            LEFT JOIN Tenants t ON t.ShopId=s.Id AND t.IsActive=1
            ORDER BY b.Name, s.ShopNumber""")
    buildings = query("SELECT * FROM Buildings ORDER BY Name")
    floors = ["Ground","First","Second","Third","Basement","Mezzanine"]
    return render_template("shops.html", shops=rows, buildings=buildings,
                           floors=floors, building_filter=building_filter)

@app.route("/shops/save", methods=["POST"])
@login_required
def shop_save():
    if not can_write():
        flash("Permission denied.", "error")
        return redirect(url_for("shops"))
    sid = request.form.get("id", "0")
    building_id = request.form["building_id"]
    shop_number = request.form["shop_number"].strip()
    floor = request.form.get("floor", "Ground")
    area = float(request.form.get("area_sqft", 0))
    rent = float(request.form.get("monthly_rent", 0))
    status = request.form.get("status", "Vacant")
    if not shop_number:
        flash("Shop number is required.", "error")
        return redirect(url_for("shops"))
    if sid == "0":
        execute("INSERT INTO Shops (BuildingId,ShopNumber,Floor,AreaSqft,MonthlyRent,Status) VALUES (?,?,?,?,?,?)",
                (building_id, shop_number, floor, area, rent, status))
        flash("Shop added successfully.", "success")
    else:
        execute("UPDATE Shops SET BuildingId=?,ShopNumber=?,Floor=?,AreaSqft=?,MonthlyRent=?,Status=? WHERE Id=?",
                (building_id, shop_number, floor, area, rent, status, sid))
        flash("Shop updated successfully.", "success")
    return redirect(url_for("shops"))

@app.route("/shops/delete/<int:sid>", methods=["POST"])
@login_required
def shop_delete(sid):
    if not can_delete():
        flash("Permission denied.", "error")
        return redirect(url_for("shops"))
    shop = query("SELECT Status FROM Shops WHERE Id=?", (sid,), one=True)
    if shop and shop["Status"] == "Occupied":
        flash("Cannot delete an occupied shop. Vacate tenant first.", "error")
        return redirect(url_for("shops"))
    execute("DELETE FROM Shops WHERE Id=?", (sid,))
    flash("Shop deleted.", "success")
    return redirect(url_for("shops"))

# ── TENANTS ───────────────────────────────────────────────────────────────────
@app.route("/tenants")
@login_required
def tenants():
    search = request.args.get("search", "")
    if search:
        rows = query("""SELECT t.*, s.ShopNumber, b.Name as building_name,
            COALESCE((SELECT SUM(AmountDue-AmountPaid) FROM RentTransactions WHERE TenantId=t.Id AND Status!='Paid'),0) as pending_dues
            FROM Tenants t LEFT JOIN Shops s ON s.Id=t.ShopId LEFT JOIN Buildings b ON b.Id=s.BuildingId
            WHERE t.IsActive=1 AND (t.Name LIKE ? OR t.Phone LIKE ? OR t.CNIC LIKE ?)
            ORDER BY t.Name""", (f"%{search}%", f"%{search}%", f"%{search}%"))
    else:
        rows = query("""SELECT t.*, s.ShopNumber, b.Name as building_name,
            COALESCE((SELECT SUM(AmountDue-AmountPaid) FROM RentTransactions WHERE TenantId=t.Id AND Status!='Paid'),0) as pending_dues
            FROM Tenants t LEFT JOIN Shops s ON s.Id=t.ShopId LEFT JOIN Buildings b ON b.Id=s.BuildingId
            WHERE t.IsActive=1 ORDER BY t.Name""")
    vacant_shops = query("""SELECT s.*, b.Name as building_name FROM Shops s
        JOIN Buildings b ON b.Id=s.BuildingId WHERE s.Status='Vacant' ORDER BY b.Name, s.ShopNumber""")
    return render_template("tenants.html", tenants=rows, vacant_shops=vacant_shops, search=search)

@app.route("/tenants/history/<int:tid>")
@login_required
def tenant_history(tid):
    history = query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name
        FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
        JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
        WHERE rt.TenantId=? ORDER BY rt.Year DESC, rt.Month DESC""", (tid,))
    tenant = query("SELECT * FROM Tenants WHERE Id=?", (tid,), one=True)
    return jsonify([dict(r) for r in history])

@app.route("/tenants/save", methods=["POST"])
@login_required
def tenant_save():
    if not can_write():
        flash("Permission denied.", "error")
        return redirect(url_for("tenants"))
    tid = request.form.get("id", "0")
    name = request.form["name"].strip()
    phone = request.form["phone"].strip()
    email = request.form.get("email", "").strip() or None
    cnic = request.form.get("cnic", "").strip() or None
    joining_date = request.form.get("joining_date", date.today().isoformat())
    shop_id = request.form.get("shop_id") or None

    if not name:
        flash("Name is required.", "error")
        return redirect(url_for("tenants"))
    if not phone:
        flash("Phone is required.", "error")
        return redirect(url_for("tenants"))

    db = get_db()
    if tid == "0":
        cur = db.execute("INSERT INTO Tenants (Name,Phone,Email,CNIC,JoiningDate,ShopId,IsActive) VALUES (?,?,?,?,?,?,1)",
                         (name, phone, email, cnic, joining_date, shop_id))
        if shop_id:
            db.execute("UPDATE Shops SET Status='Occupied' WHERE Id=?", (shop_id,))
        db.commit()
        flash("Tenant added successfully.", "success")
    else:
        db.execute("UPDATE Tenants SET Name=?,Phone=?,Email=?,CNIC=?,JoiningDate=? WHERE Id=?",
                   (name, phone, email, cnic, joining_date, tid))
        db.commit()
        flash("Tenant updated successfully.", "success")
    return redirect(url_for("tenants"))

@app.route("/tenants/vacate/<int:tid>", methods=["POST"])
@login_required
def tenant_vacate(tid):
    if not can_write():
        flash("Permission denied.", "error")
        return redirect(url_for("tenants"))
    db = get_db()
    tenant = db.execute("SELECT * FROM Tenants WHERE Id=?", (tid,)).fetchone()
    if tenant and tenant["ShopId"]:
        db.execute("UPDATE Shops SET Status='Vacant' WHERE Id=?", (tenant["ShopId"],))
    db.execute("UPDATE Tenants SET IsActive=0, ShopId=NULL WHERE Id=?", (tid,))
    db.commit()
    flash("Tenant vacated successfully.", "success")
    return redirect(url_for("tenants"))

# ── RENT ──────────────────────────────────────────────────────────────────────
@app.route("/rent")
@login_required
def rent():
    now = datetime.now()
    building_filter = request.args.get("building_id", "")
    status_filter = request.args.get("status", "")
    month_filter = request.args.get("month", str(now.month))
    year_filter = request.args.get("year", str(now.year))

    where, args = ["1=1"], []
    if building_filter:
        where.append("s.BuildingId=?"); args.append(building_filter)
    if status_filter:
        where.append("rt.Status=?"); args.append(status_filter)
    if month_filter:
        where.append("rt.Month=?"); args.append(int(month_filter))
    if year_filter:
        where.append("rt.Year=?"); args.append(int(year_filter))

    transactions = query(f"""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name
        FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
        JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
        WHERE {' AND '.join(where)}
        ORDER BY rt.Year DESC, rt.Month DESC, b.Name, s.ShopNumber""", args)

    buildings = query("SELECT * FROM Buildings ORDER BY Name")
    occupied_shops = query("""SELECT s.*, b.Name as building_name FROM Shops s
        JOIN Buildings b ON b.Id=s.BuildingId WHERE s.Status='Occupied' ORDER BY b.Name, s.ShopNumber""")

    months = list(range(1, 13))
    years = [now.year - 2, now.year - 1, now.year, now.year + 1]

    return render_template("rent.html", transactions=transactions, buildings=buildings,
                           occupied_shops=occupied_shops, months=months, years=years,
                           building_filter=building_filter, status_filter=status_filter,
                           month_filter=month_filter, year_filter=year_filter,
                           statuses=["", "Paid", "Partial", "Unpaid"])

@app.route("/rent/get_shop_tenant/<int:shop_id>")
@login_required
def get_shop_tenant(shop_id):
    shop = query("SELECT * FROM Shops WHERE Id=?", (shop_id,), one=True)
    tenant = query("SELECT * FROM Tenants WHERE ShopId=? AND IsActive=1", (shop_id,), one=True)
    return jsonify({
        "monthly_rent": shop["MonthlyRent"] if shop else 0,
        "tenant_id": tenant["Id"] if tenant else None,
        "tenant_name": tenant["Name"] if tenant else ""
    })

@app.route("/rent/save", methods=["POST"])
@login_required
def rent_save():
    if not can_write():
        flash("Permission denied.", "error")
        return redirect(url_for("rent"))
    shop_id = int(request.form["shop_id"])
    tenant_id = int(request.form["tenant_id"])
    month = int(request.form["month"])
    year = int(request.form["year"])
    amount_due = float(request.form["amount_due"])
    amount_paid = float(request.form["amount_paid"])
    notes = request.form.get("notes", "").strip() or None

    due_date = f"{year}-{month:02d}-05"
    db = get_db()
    existing = db.execute("SELECT * FROM RentTransactions WHERE ShopId=? AND TenantId=? AND Month=? AND Year=?",
                           (shop_id, tenant_id, month, year)).fetchone()

    if amount_paid <= 0:
        new_status = "Unpaid"
    elif amount_paid >= amount_due:
        new_status = "Paid"
    else:
        new_status = "Partial"
    paid_date = datetime.now().strftime("%Y-%m-%d") if amount_paid > 0 else None

    if not existing:
        db.execute("INSERT INTO RentTransactions (ShopId,TenantId,Month,Year,DueDate,PaidDate,AmountDue,AmountPaid,Status,Notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (shop_id, tenant_id, month, year, due_date, paid_date, amount_due, amount_paid, new_status, notes))
    else:
        total_paid = existing["AmountPaid"] + amount_paid
        if total_paid <= 0:
            new_status = "Unpaid"
        elif total_paid >= amount_due:
            new_status = "Paid"
        else:
            new_status = "Partial"
        db.execute("UPDATE RentTransactions SET AmountPaid=?,PaidDate=?,Status=?,Notes=? WHERE Id=?",
                   (total_paid, paid_date, new_status, notes, existing["Id"]))
    db.commit()
    flash("Payment recorded successfully.", "success")
    return redirect(url_for("rent"))

# ── PENDING DUES ───────────────────────────────────────────────────────────────
@app.route("/pending")
@login_required
def pending():
    building_filter = request.args.get("building_id", "")
    if building_filter:
        rows = query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name,
            (rt.AmountDue-rt.AmountPaid) as remaining_due
            FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
            JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
            WHERE rt.Status!='Paid' AND s.BuildingId=?
            ORDER BY remaining_due DESC""", (building_filter,))
    else:
        rows = query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name,
            (rt.AmountDue-rt.AmountPaid) as remaining_due
            FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
            JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
            WHERE rt.Status!='Paid' ORDER BY remaining_due DESC""")
    total = sum(r["remaining_due"] for r in rows)
    buildings = query("SELECT * FROM Buildings ORDER BY Name")
    return render_template("pending.html", dues=rows, total=total,
                           buildings=buildings, building_filter=building_filter)

# ── REPORTS ───────────────────────────────────────────────────────────────────
@app.route("/reports")
@login_required
def reports():
    now = datetime.now()
    buildings = query("SELECT * FROM Buildings ORDER BY Name")
    months = list(range(1, 13))
    years = [now.year - 2, now.year - 1, now.year, now.year + 1]
    return render_template("reports.html", buildings=buildings, months=months,
                           years=years, today=now.strftime("%Y-%m-%d"))

def get_monthly_transactions(month, year, building_id=None):
    if building_id:
        return query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name
            FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
            JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
            WHERE rt.Month=? AND rt.Year=? AND s.BuildingId=?
            ORDER BY b.Name, s.ShopNumber""", (month, year, building_id))
    return query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name
        FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
        JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
        WHERE rt.Month=? AND rt.Year=?
        ORDER BY b.Name, s.ShopNumber""", (month, year))

@app.route("/reports/monthly_csv")
@login_required
def report_monthly_csv():
    month = int(request.args.get("month", datetime.now().month))
    year = int(request.args.get("year", datetime.now().year))
    rows = get_monthly_transactions(month, year)
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(["Tenant","Shop","Building","Month","Year","Due Date","Paid Date","Amount Due","Amount Paid","Remaining","Status"])
    for r in rows:
        remaining = r["AmountDue"] - r["AmountPaid"]
        w.writerow([r["tenant_name"], r["ShopNumber"], r["building_name"],
                    r["Month"], r["Year"], r["DueDate"], r["PaidDate"] or "",
                    r["AmountDue"], r["AmountPaid"], remaining, r["Status"]])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()),
                     mimetype="text/csv", as_attachment=True,
                     download_name=f"Monthly_Rent_{datetime(year,month,1).strftime('%B_%Y')}.csv")

@app.route("/reports/monthly_pdf")
@login_required
def report_monthly_pdf():
    month = int(request.args.get("month", datetime.now().month))
    year = int(request.args.get("year", datetime.now().year))
    rows = get_monthly_transactions(month, year)
    title = f"Monthly Rent Collection — {datetime(year, month, 1).strftime('%B %Y')}"
    headers = ["Tenant","Shop","Building","Amount Due","Amount Paid","Remaining","Status"]
    data = [[r["tenant_name"], r["ShopNumber"], r["building_name"],
             f"PKR {r['AmountDue']:,.0f}", f"PKR {r['AmountPaid']:,.0f}",
             f"PKR {r['AmountDue']-r['AmountPaid']:,.0f}", r["Status"]] for r in rows]
    return generate_pdf(title, headers, data, f"Monthly_Rent_{year}_{month:02d}.pdf")

@app.route("/reports/pending_csv")
@login_required
def report_pending_csv():
    building_id = request.args.get("building_id") or None
    rows = query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name,
        (rt.AmountDue-rt.AmountPaid) as remaining_due
        FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
        JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
        WHERE rt.Status!='Paid'""" + (" AND s.BuildingId=?" if building_id else "") + " ORDER BY remaining_due DESC",
        (building_id,) if building_id else ())
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(["Tenant","Shop","Building","Month","Year","Amount Due","Amount Paid","Remaining","Status"])
    for r in rows:
        w.writerow([r["tenant_name"], r["ShopNumber"], r["building_name"],
                    r["Month"], r["Year"], r["AmountDue"], r["AmountPaid"], r["remaining_due"], r["Status"]])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()), mimetype="text/csv",
                     as_attachment=True, download_name="Pending_Dues.csv")

@app.route("/reports/pending_pdf")
@login_required
def report_pending_pdf():
    building_id = request.args.get("building_id") or None
    rows = query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name,
        (rt.AmountDue-rt.AmountPaid) as remaining_due
        FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
        JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
        WHERE rt.Status!='Paid'""" + (" AND s.BuildingId=?" if building_id else "") + " ORDER BY remaining_due DESC",
        (building_id,) if building_id else ())
    headers = ["Tenant","Shop","Building","Month/Year","Amount Due","Remaining","Status"]
    data = [[r["tenant_name"], r["ShopNumber"], r["building_name"],
             f"{datetime(r['Year'],r['Month'],1).strftime('%b %Y')}",
             f"PKR {r['AmountDue']:,.0f}", f"PKR {r['remaining_due']:,.0f}", r["Status"]] for r in rows]
    return generate_pdf("Pending Dues Report", headers, data, "Pending_Dues.pdf")

@app.route("/reports/vacant_csv")
@login_required
def report_vacant_csv():
    rows = query("""SELECT s.*, b.Name as building_name FROM Shops s
        JOIN Buildings b ON b.Id=s.BuildingId WHERE s.Status='Vacant' ORDER BY b.Name, s.ShopNumber""")
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(["Building","Shop Number","Floor","Area (sqft)","Monthly Rent"])
    for r in rows:
        w.writerow([r["building_name"], r["ShopNumber"], r["Floor"], r["AreaSqft"], r["MonthlyRent"]])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()), mimetype="text/csv",
                     as_attachment=True, download_name="Vacant_Shops.csv")

@app.route("/reports/vacant_pdf")
@login_required
def report_vacant_pdf():
    rows = query("""SELECT s.*, b.Name as building_name FROM Shops s
        JOIN Buildings b ON b.Id=s.BuildingId WHERE s.Status='Vacant' ORDER BY b.Name, s.ShopNumber""")
    headers = ["Building","Shop Number","Floor","Area (sqft)","Monthly Rent"]
    data = [[r["building_name"], r["ShopNumber"], r["Floor"], r["AreaSqft"],
             f"PKR {r['MonthlyRent']:,.0f}"] for r in rows]
    return generate_pdf("Vacant Shops Report", headers, data, "Vacant_Shops.pdf")

@app.route("/reports/weekly_csv")
@login_required
def report_weekly_csv():
    cutoff = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    rows = query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name
        FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
        JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
        WHERE rt.PaidDate IS NOT NULL AND rt.PaidDate >= ? ORDER BY rt.PaidDate DESC""", (cutoff,))
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(["Tenant","Shop","Building","Paid Date","Amount Paid","Status"])
    for r in rows:
        w.writerow([r["tenant_name"], r["ShopNumber"], r["building_name"], r["PaidDate"], r["AmountPaid"], r["Status"]])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()), mimetype="text/csv",
                     as_attachment=True, download_name="Weekly_Report.csv")

@app.route("/reports/daily_csv")
@login_required
def report_daily_csv():
    sel_date = request.args.get("date", date.today().isoformat())
    rows = query("""SELECT rt.*, t.Name as tenant_name, s.ShopNumber, b.Name as building_name
        FROM RentTransactions rt JOIN Tenants t ON t.Id=rt.TenantId
        JOIN Shops s ON s.Id=rt.ShopId JOIN Buildings b ON b.Id=s.BuildingId
        WHERE rt.PaidDate=? ORDER BY b.Name, s.ShopNumber""", (sel_date,))
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(["Tenant","Shop","Building","Paid Date","Amount Paid","Status"])
    for r in rows:
        w.writerow([r["tenant_name"], r["ShopNumber"], r["building_name"], r["PaidDate"], r["AmountPaid"], r["Status"]])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()), mimetype="text/csv",
                     as_attachment=True, download_name=f"Daily_Report_{sel_date}.csv")

@app.route("/reports/building_wise_csv")
@login_required
def report_building_wise_csv():
    month = int(request.args.get("month", datetime.now().month))
    year = int(request.args.get("year", datetime.now().year))
    buildings = query("SELECT * FROM Buildings ORDER BY Name")
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow([f"Building-wise Rent Report — {datetime(year,month,1).strftime('%B %Y')}"])
    w.writerow(["Building","Total Due","Total Collected","Pending"])
    for b in buildings:
        txns = query("SELECT * FROM RentTransactions rt JOIN Shops s ON s.Id=rt.ShopId WHERE s.BuildingId=? AND rt.Month=? AND rt.Year=?",
                     (b["Id"], month, year))
        due = sum(t["AmountDue"] for t in txns)
        paid = sum(t["AmountPaid"] for t in txns)
        w.writerow([b["Name"], due, paid, due - paid])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()), mimetype="text/csv",
                     as_attachment=True, download_name=f"BuildingWise_{year}_{month:02d}.csv")

@app.route("/reports/building_wise_pdf")
@login_required
def report_building_wise_pdf():
    month = int(request.args.get("month", datetime.now().month))
    year = int(request.args.get("year", datetime.now().year))
    buildings = query("SELECT * FROM Buildings ORDER BY Name")
    headers = ["Building","Total Due","Total Collected","Pending"]
    data = []
    for b in buildings:
        txns = query("SELECT * FROM RentTransactions rt JOIN Shops s ON s.Id=rt.ShopId WHERE s.BuildingId=? AND rt.Month=? AND rt.Year=?",
                     (b["Id"], month, year))
        due = sum(t["AmountDue"] for t in txns)
        paid = sum(t["AmountPaid"] for t in txns)
        data.append([b["Name"], f"PKR {due:,.0f}", f"PKR {paid:,.0f}", f"PKR {due-paid:,.0f}"])
    title = f"Building-wise Report — {datetime(year,month,1).strftime('%B %Y')}"
    return generate_pdf(title, headers, data, f"BuildingWise_{year}_{month:02d}.pdf")

def generate_pdf(title, headers, data_rows, filename):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), topMargin=1.5*cm, bottomMargin=1.5*cm,
                            leftMargin=1.5*cm, rightMargin=1.5*cm)
    styles = getSampleStyleSheet()
    story = []

    title_style = ParagraphStyle("Title", parent=styles["Title"], fontSize=16,
                                 textColor=colors.HexColor("#6366F1"), spaceAfter=6)
    story.append(Paragraph(title, title_style))
    story.append(Paragraph(f"Generated: {datetime.now().strftime('%d %B %Y, %I:%M %p')}",
                           ParagraphStyle("Sub", parent=styles["Normal"], fontSize=9,
                                          textColor=colors.HexColor("#64748B"), spaceAfter=12)))

    table_data = [headers] + (data_rows if data_rows else [["No data available"] + [""] * (len(headers)-1)])
    col_width = (landscape(A4)[0] - 3*cm) / len(headers)
    t = Table(table_data, colWidths=[col_width] * len(headers), repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#6366F1")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,0), 9),
        ("ALIGN", (0,0), (-1,-1), "LEFT"),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("FONTSIZE", (0,1), (-1,-1), 8),
        ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#E2E8F0")),
        ("TOPPADDING", (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("LEFTPADDING", (0,0), (-1,-1), 6),
    ]))
    story.append(t)
    doc.build(story)
    buf.seek(0)
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=filename)

# ── SETTINGS ──────────────────────────────────────────────────────────────────
@app.route("/settings", methods=["GET","POST"])
@login_required
def settings():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "rent_settings":
            due_day = request.form.get("rent_due_day", "5")
            execute("INSERT INTO Settings(Key,Value) VALUES(?,?) ON CONFLICT(Key) DO UPDATE SET Value=?",
                    ("RentDueDay", due_day, due_day))
            flash("Settings saved.", "success")
        elif action == "backup":
            backup_name = f"PropertyManager_Backup_{datetime.now().strftime('%Y%m%d_%H%M')}.db"
            backup_path = os.path.join(os.path.dirname(DB_PATH), backup_name)
            shutil.copy2(DB_PATH, backup_path)
            return send_file(backup_path, as_attachment=True, download_name=backup_name)
        return redirect(url_for("settings"))

    due_day = query("SELECT Value FROM Settings WHERE Key='RentDueDay'", one=True)
    due_day = int(due_day[0]) if due_day else 5
    return render_template("settings.html", due_day=due_day, db_path=DB_PATH,
                           due_days=list(range(1, 29)))

# ── USERS ─────────────────────────────────────────────────────────────────────
@app.route("/users")
@login_required
@admin_required
def users():
    rows = query("SELECT * FROM Users ORDER BY Username")
    return render_template("users.html", users=rows, roles=["Admin","DataCollector","Viewer"])

@app.route("/users/save", methods=["POST"])
@login_required
@admin_required
def user_save():
    uid = request.form.get("id", "0")
    username = request.form["username"].strip()
    role = request.form["role"]
    is_active = 1 if request.form.get("is_active") else 0
    password = request.form.get("password", "").strip()

    if not username:
        flash("Username is required.", "error")
        return redirect(url_for("users"))
    if uid == "0":
        if not password:
            flash("Password is required for new user.", "error")
            return redirect(url_for("users"))
        execute("INSERT INTO Users (Username,PasswordHash,Role,IsActive) VALUES (?,?,?,?)",
                (username, hash_password(password), role, is_active))
        flash("User added.", "success")
    else:
        execute("UPDATE Users SET Username=?,Role=?,IsActive=? WHERE Id=?", (username, role, is_active, uid))
        if password:
            execute("UPDATE Users SET PasswordHash=? WHERE Id=?", (hash_password(password), uid))
        flash("User updated.", "success")
    return redirect(url_for("users"))

if __name__ == "__main__":
    init_db()
    app.run(debug=False, port=5000)