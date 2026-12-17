import os, re, base64, secrets, sqlite3, unicodedata
from functools import wraps
from flask import (Flask, g, render_template, request, redirect, url_for,
                   session, abort, send_from_directory, jsonify, flash)
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOADS = os.path.join(BASE, "uploads")
DB = os.path.join(BASE, "tattoo.db")
STATUS = ["novo", "orçado", "agendado", "fechado", "perdido"]
os.makedirs(UPLOADS, exist_ok=True)

app = Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY", "troque-esta-chave"),
                  MAX_CONTENT_LENGTH=8 * 1024 * 1024)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tattooers(
  id INTEGER PRIMARY KEY, name TEXT, slug TEXT UNIQUE, email TEXT UNIQUE,
  pw TEXT, whatsapp TEXT);
CREATE TABLE IF NOT EXISTS leads(
  id INTEGER PRIMARY KEY, tattooer_id INTEGER, client_name TEXT,
  client_whatsapp TEXT, description TEXT, image TEXT,
  status TEXT DEFAULT 'novo', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS stock(
  id INTEGER PRIMARY KEY, tattooer_id INTEGER, item TEXT,
  qty INTEGER DEFAULT 0, min_qty INTEGER DEFAULT 1);
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if "tid" not in session:
            return redirect(url_for("login"))
        return f(*a, **k)
    return w

def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "estudio"

@app.route("/")
def index():
    return redirect(url_for("painel"))

@app.route("/cadastro", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        name, email, pw = f["name"].strip(), f["email"].strip().lower(), f["pw"]
        if len(pw) < 6 or not name or not email:
            flash("Preencha tudo (senha com 6+ caracteres).")
            return render_template("auth.html", mode="register")
        slug, n = slugify(name), 1
        while db().execute("SELECT 1 FROM tattooers WHERE slug=?", (slug,)).fetchone():
            n += 1
            slug = f"{slugify(name)}-{n}"
        try:
            cur = db().execute(
                "INSERT INTO tattooers(name,slug,email,pw,whatsapp) VALUES(?,?,?,?,?)",
                (name, slug, email, generate_password_hash(pw),
                 re.sub(r"\D", "", f.get("whatsapp", ""))))
            db().commit()
        except sqlite3.IntegrityError:
            flash("Esse e-mail já está cadastrado.")
            return render_template("auth.html", mode="register")
        session["tid"] = cur.lastrowid
        return redirect(url_for("painel"))
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        t = db().execute("SELECT * FROM tattooers WHERE email=?",
                         (request.form["email"].strip().lower(),)).fetchone()
        if t and check_password_hash(t["pw"], request.form["pw"]):
            session["tid"] = t["id"]
            return redirect(url_for("painel"))
        flash("E-mail ou senha incorretos.")
    return render_template("auth.html", mode="login")

@app.route("/sair")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/painel")
@login_required
def painel():
    tid = session["tid"]
    me = db().execute("SELECT * FROM tattooers WHERE id=?", (tid,)).fetchone()
    leads = db().execute("SELECT * FROM leads WHERE tattooer_id=? ORDER BY id DESC", (tid,)).fetchall()
    stock = db().execute("SELECT * FROM stock WHERE tattooer_id=? ORDER BY item", (tid,)).fetchall()
    return render_template("painel.html", me=me, leads=leads, stock=stock, STATUS=STATUS, **X["context"](tid))

def own_lead(lid):
    l = db().execute("SELECT * FROM leads WHERE id=? AND tattooer_id=?",
                     (lid, session["tid"])).fetchone()
    if not l:
        abort(404)
    return l

@app.route("/lead/<int:lid>/status", methods=["POST"])
@login_required
def lead_status(lid):
    own_lead(lid)
    s = request.form.get("status")
    if s in STATUS:
        db().execute("UPDATE leads SET status=? WHERE id=?", (s, lid))
        db().commit()
    return redirect(url_for("painel"))

@app.route("/lead/<int:lid>/img")
@login_required
def lead_img(lid):  # só o tatuador dono do pedido vê a imagem
    return send_from_directory(UPLOADS, own_lead(lid)["image"])

@app.route("/estoque", methods=["POST"])
@login_required
def stock_add():
    item = request.form["item"].strip()
    if item:
        db().execute("INSERT INTO stock(tattooer_id,item,qty,min_qty) VALUES(?,?,?,?)",
                     (session["tid"], item, int(request.form.get("qty") or 0),
                      int(request.form.get("min_qty") or 1)))
        db().commit()
    return redirect(url_for("painel"))

@app.route("/estoque/<int:sid>", methods=["POST"])
@login_required
def stock_delta(sid):
    d = int(request.form.get("delta", 0))
    db().execute("UPDATE stock SET qty=MAX(0,qty+?) WHERE id=? AND tattooer_id=?",
                 (d, sid, session["tid"]))
    db().commit()
    if d < 0:
        X["stock_alert"](sid)
    return redirect(url_for("painel"))

@app.route("/t/<slug>")
def simulator(slug):
    t = db().execute("SELECT name,slug FROM tattooers WHERE slug=?", (slug,)).fetchone()
    if not t:
        abort(404)
    return render_template("simulador.html", t=t)

@app.route("/t/<slug>/enviar", methods=["POST"])
def send_quote(slug):
    t = db().execute("SELECT id FROM tattooers WHERE slug=?", (slug,)).fetchone()
    if not t:
        abort(404)
    d = request.get_json(silent=True) or {}
    name = (d.get("name") or "").strip()[:80]
    wpp = re.sub(r"\D", "", d.get("whatsapp") or "")[:15]
    imgs = d.get("images") or ([d["image"]] if d.get("image") else [])
    if not name or len(wpp) < 10 or not isinstance(imgs, list) or not 1 <= len(imgs) <= 4:
        return jsonify(ok=False, error="Preencha nome, WhatsApp e posicione a tattoo."), 400
    raws = []
    for img in imgs:
        try:
            if not str(img).startswith("data:image/jpeg;base64,"):
                raise ValueError
            raw = base64.b64decode(img.split(",", 1)[1], validate=True)
            if len(raw) > 3 * 1024 * 1024 or not raw.startswith(b"\xff\xd8"):
                raise ValueError
        except Exception:
            return jsonify(ok=False, error="Imagem inválida."), 400
        raws.append(raw)
    files = []
    for raw in raws:
        fname = secrets.token_urlsafe(16) + ".jpg"  # nome imprevisível
        with open(os.path.join(UPLOADS, fname), "wb") as fh:
            fh.write(raw)
        files.append(fname)
    cur = db().execute("INSERT INTO leads(tattooer_id,client_name,client_whatsapp,description,image) VALUES(?,?,?,?,?)",
                       (t["id"], name, wpp, (d.get("description") or "")[:1000], files[0]))
    for f in files[1:]:
        db().execute("INSERT INTO lead_images(lead_id,file) VALUES(?,?)", (cur.lastrowid, f))
    db().commit()
    X["new_lead"](t["id"], name, wpp)
    return jsonify(ok=True)

with sqlite3.connect(DB) as c:
    c.executescript(SCHEMA)

import extras
X = extras.register(app, db, login_required, UPLOADS)

if __name__ == "__main__":
    app.run(debug=True)
