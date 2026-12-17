"""CRM extra: contas fixas, agenda, alertas, avisos por e-mail/WhatsApp e exclusão de pedidos."""
import os, json, smtplib, calendar, urllib.request, urllib.parse
from datetime import datetime, date, timedelta, timezone
from email.message import EmailMessage
from flask import request, session, redirect, url_for, abort, jsonify, send_from_directory

BR = timezone(timedelta(hours=-3))
SCHEMA = """
CREATE TABLE IF NOT EXISTS bills(id INTEGER PRIMARY KEY, tattooer_id INTEGER, name TEXT,
  amount REAL, due TEXT, recurring INTEGER DEFAULT 1, paid INTEGER DEFAULT 0, reminded_due TEXT);
CREATE TABLE IF NOT EXISTS lead_images(id INTEGER PRIMARY KEY, lead_id INTEGER, file TEXT);
CREATE TABLE IF NOT EXISTS appts(id INTEGER PRIMARY KEY, tattooer_id INTEGER, client_name TEXT,
  client_whatsapp TEXT, client_email TEXT, at TEXT, notes TEXT, reminded INTEGER DEFAULT 0);
"""
_now = lambda: datetime.now(BR).replace(tzinfo=None)
_digits = lambda s: "".join(c for c in (s or "") if c.isdigit())
def _wa(s):
    d = _digits(s)
    return d if d.startswith("55") and len(d) >= 12 else "55" + d
def _money(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
def _add_month(d):
    y, m = d.year + (d.month == 12), d.month % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))

def send_email(to, subject, body):  # precisa de SMTP_HOST (+ SMTP_USER, SMTP_PASS, SMTP_FROM) no ambiente
    host = os.environ.get("SMTP_HOST")
    if not (host and to):
        return False
    try:
        m = EmailMessage()
        m["Subject"], m["To"] = subject, to
        m["From"] = os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER", "")
        m.set_content(body)
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587)), timeout=15) as s:
            s.starttls()
            if os.environ.get("SMTP_USER"):
                s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASS", ""))
            s.send_message(m)
        return True
    except Exception as e:
        print("e-mail falhou:", e)
        return False

def send_whatsapp(number, text):  # precisa de WHATSAPP_WEBHOOK_URL (serviço de envio); ajustar ao formato dele
    url = os.environ.get("WHATSAPP_WEBHOOK_URL")
    if not (url and number):
        return False
    try:
        req = urllib.request.Request(url, json.dumps({"to": _wa(number), "text": text}).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception as e:
        print("whatsapp falhou:", e)
        return False

def register(app, db, login_required, UPLOADS):
    with app.app_context():
        db().executescript(SCHEMA)
        db().commit()

    def notify_tattooer(tid, subject, text):
        t = db().execute("SELECT email, whatsapp FROM tattooers WHERE id=?", (tid,)).fetchone()
        if t:
            send_email(t["email"], subject, text)
            send_whatsapp(t["whatsapp"], f"{subject}\n{text}")

    def new_lead(tid, name, wpp):
        try:
            notify_tattooer(tid, "Novo pedido de orçamento", f"{name} (WhatsApp {wpp}) enviou uma simulação. Veja no painel.")
        except Exception as e:
            print("aviso falhou:", e)

    def stock_alert(sid):
        s = db().execute("SELECT * FROM stock WHERE id=?", (sid,)).fetchone()
        if s and s["qty"] <= s["min_qty"]:
            try:
                notify_tattooer(s["tattooer_id"], "Estoque baixo", f"{s['item']}: restam {s['qty']} (mínimo {s['min_qty']}).")
            except Exception as e:
                print("aviso falhou:", e)

    def check_reminders():
        now, sent = _now(), {"sessoes": 0, "contas": 0}
        for a in db().execute("SELECT a.*, t.name studio FROM appts a JOIN tattooers t ON t.id=a.tattooer_id WHERE reminded=0"):
            dt = datetime.fromisoformat(a["at"])
            if now <= dt <= now + timedelta(hours=24):
                label = dt.strftime("%d/%m às %H:%M")
                notify_tattooer(a["tattooer_id"], "Sessão marcada em breve", f"{a['client_name']} — {label}. {a['notes'] or ''}")
                msg = f"Olá {a['client_name']}! Lembrete da sua sessão com {a['studio']}: {label}. Qualquer imprevisto, é só avisar por aqui."
                send_email(a["client_email"], f"Lembrete: sua sessão em {label}", msg)
                send_whatsapp(a["client_whatsapp"], msg)
                db().execute("UPDATE appts SET reminded=1 WHERE id=?", (a["id"],)); sent["sessoes"] += 1
        for b in db().execute("SELECT * FROM bills WHERE paid=0"):
            if date.fromisoformat(b["due"]) <= now.date() + timedelta(days=3) and b["reminded_due"] != b["due"]:
                notify_tattooer(b["tattooer_id"], "Conta a vencer", f"{b['name']} ({_money(b['amount'] or 0)}) vence em {date.fromisoformat(b['due']).strftime('%d/%m/%Y')}.")
                db().execute("UPDATE bills SET reminded_due=? WHERE id=?", (b["due"], b["id"])); sent["contas"] += 1
        db().commit()
        return sent

    @app.route("/cron/<token>")  # chame a cada ~10 min com um agendador externo
    def cron(token):
        if not os.environ.get("CRON_TOKEN") or token != os.environ["CRON_TOKEN"]:
            abort(404)
        return jsonify(check_reminders())

    @app.route("/lead/<int:lid>/excluir", methods=["POST"])
    @login_required
    def lead_delete(lid):
        l = db().execute("SELECT image FROM leads WHERE id=? AND tattooer_id=?", (lid, session["tid"])).fetchone()
        if l:
            files = [l["image"]] + [r["file"] for r in db().execute("SELECT file FROM lead_images WHERE lead_id=?", (lid,))]
            for f in files:
                try:
                    os.remove(os.path.join(UPLOADS, f))
                except OSError:
                    pass
            db().execute("DELETE FROM lead_images WHERE lead_id=?", (lid,))
            db().execute("DELETE FROM leads WHERE id=?", (lid,)); db().commit()
        return redirect(url_for("painel"))

    @app.route("/lead/<int:lid>/imgs/<int:fid>")
    @login_required
    def lead_extra_img(lid, fid):  # demais fotos do pedido; só o tatuador dono vê
        r = db().execute("SELECT li.file FROM lead_images li JOIN leads l ON l.id=li.lead_id "
                         "WHERE li.id=? AND l.id=? AND l.tattooer_id=?", (fid, lid, session["tid"])).fetchone()
        if not r:
            abort(404)
        return send_from_directory(UPLOADS, r["file"])

    @app.route("/contas", methods=["POST"])
    @login_required
    def bill_add():
        f = request.form
        try:
            due = date.fromisoformat(f["due"]).isoformat()
            amount = float((f.get("amount") or "0").replace(",", "."))
        except ValueError:
            return redirect(url_for("painel"))
        if f.get("name", "").strip():
            db().execute("INSERT INTO bills(tattooer_id,name,amount,due,recurring) VALUES(?,?,?,?,?)",
                         (session["tid"], f["name"].strip()[:60], amount, due, 1 if f.get("recurring") else 0))
            db().commit()
        return redirect(url_for("painel") + "#contas")

    @app.route("/contas/<int:bid>/pagar", methods=["POST"])
    @login_required
    def bill_pay(bid):
        b = db().execute("SELECT * FROM bills WHERE id=? AND tattooer_id=?", (bid, session["tid"])).fetchone()
        if b and b["recurring"]:
            db().execute("UPDATE bills SET due=?, reminded_due=NULL WHERE id=?", (_add_month(date.fromisoformat(b["due"])).isoformat(), bid))
        elif b:
            db().execute("UPDATE bills SET paid=1 WHERE id=?", (bid,))
        db().commit()
        return redirect(url_for("painel") + "#contas")

    @app.route("/contas/<int:bid>/excluir", methods=["POST"])
    @login_required
    def bill_delete(bid):
        db().execute("DELETE FROM bills WHERE id=? AND tattooer_id=?", (bid, session["tid"])); db().commit()
        return redirect(url_for("painel") + "#contas")

    @app.route("/agenda", methods=["POST"])
    @login_required
    def appt_add():
        f = request.form
        try:
            at = datetime.fromisoformat(f["at"]).strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            return redirect(url_for("painel"))
        if f.get("client_name", "").strip():
            db().execute("INSERT INTO appts(tattooer_id,client_name,client_whatsapp,client_email,at,notes) VALUES(?,?,?,?,?,?)",
                         (session["tid"], f["client_name"].strip()[:80], _digits(f.get("client_whatsapp"))[:15],
                          f.get("client_email", "").strip()[:120], at, f.get("notes", "")[:300]))
            db().commit()
        return redirect(url_for("painel") + "#agenda")

    @app.route("/agenda/<int:aid>/excluir", methods=["POST"])
    @login_required
    def appt_delete(aid):
        db().execute("DELETE FROM appts WHERE id=? AND tattooer_id=?", (aid, session["tid"])); db().commit()
        return redirect(url_for("painel") + "#agenda")

    def context(tid):
        now = _now()
        studio = db().execute("SELECT name FROM tattooers WHERE id=?", (tid,)).fetchone()["name"]
        alerts, bills, appts = [], [], []
        for b in db().execute("SELECT * FROM bills WHERE tattooer_id=? AND paid=0 ORDER BY due", (tid,)):
            d = date.fromisoformat(b["due"]); days = (d - now.date()).days
            state = "vencida" if days < 0 else "em-breve" if days <= 3 else "ok"
            bills.append(dict(id=b["id"], name=b["name"], amount=_money(b["amount"] or 0), due=d.strftime("%d/%m/%Y"),
                              recurring=b["recurring"], state=state))
            if state != "ok":
                alerts.append(f"Conta {'VENCIDA' if state == 'vencida' else 'a vencer'}: {b['name']} — {d.strftime('%d/%m')}")
        for a in db().execute("SELECT * FROM appts WHERE tattooer_id=? AND at>=? ORDER BY at",
                              (tid, (now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"))):
            dt = datetime.fromisoformat(a["at"]); label = dt.strftime("%d/%m às %H:%M")
            msg = f"Olá {a['client_name']}! Lembrete da sua sessão com {studio}: {label}. Qualquer imprevisto, é só avisar por aqui."
            appts.append(dict(id=a["id"], client_name=a["client_name"], label=label, notes=a["notes"],
                              wa="https://wa.me/" + _wa(a["client_whatsapp"]) + "?text=" + urllib.parse.quote(msg)))
            if dt <= now + timedelta(hours=24):
                alerts.append(f"Sessão em breve: {a['client_name']} — {label}")
        for s in db().execute("SELECT item, qty FROM stock WHERE tattooer_id=? AND qty<=min_qty", (tid,)):
            alerts.append(f"Estoque baixo: {s['item']} (restam {s['qty']})")
        n = db().execute("SELECT COUNT(*) c FROM leads WHERE tattooer_id=? AND status='novo'", (tid,)).fetchone()["c"]
        if n:
            alerts.append(f"{n} pedido(s) de orçamento novo(s) aguardando resposta")
        pre = None
        lid = request.args.get("lead", type=int)
        if lid:
            l = db().execute("SELECT client_name, client_whatsapp FROM leads WHERE id=? AND tattooer_id=?", (lid, tid)).fetchone()
            pre = dict(l) if l else None
        imgs = {}
        for r in db().execute("SELECT li.id, li.lead_id FROM lead_images li JOIN leads l ON l.id=li.lead_id "
                              "WHERE l.tattooer_id=? ORDER BY li.id", (tid,)):
            imgs.setdefault(r["lead_id"], []).append(r["id"])
        return dict(alerts=alerts, bills=bills, appts=appts, pre=pre, imgs=imgs)

    return dict(context=context, new_lead=new_lead, stock_alert=stock_alert)
