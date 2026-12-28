import csv
import io
import json
import mimetypes
import os
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from auth import create_token, hash_password, verify_password, verify_token
from backup import push_backup_to_github, restore_from_backup_if_empty, start_backup_scheduler
from db import DB_PATH, get_connection, init_db

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / "public"
CHILE_TZ = ZoneInfo("America/Santiago")
DAYS_ES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

LIKERT_4 = ["Totalmente en desacuerdo", "En desacuerdo", "De acuerdo", "Totalmente de acuerdo"]

EXCEL_DIMENSIONS = [
    ("q1_usted_es", "Usted es", ["Paciente", "Acompañante"]),
    ("q2_servicio", "Servicio de Urgencia Evaluado", ["SAPU Lampa", "SUR Batuco", "SUR JUAN PABLO II"]),
    ("q3_horario", "Horario Aproximado", ["Mañana (08:00 - 12:00)", "Tarde (12:01 - 18:00)", "Noche (18:01 - 23:59)", "Madrugada (00:00 - 07:59)"]),
    ("q4_bienvenida", "Escala Bienvenida", ["Muy Bueno", "Bueno", "Regular", "Malo", "No Corresponde"]),
    ("q5_triage", "Explicación Triage", ["Si", "No", "No recuerdo"]),
    ("q6_atencion_clinica", "Escala Atención Clínica", ["Muy Bueno", "Bueno", "Regular", "Malo", "No tuve contacto"]),
    ("q7_acuerdo", "Nivel de Acuerdo", ["Muy de acuerdo", "De acuerdo", "Desacuerdo", "Muy en desacuerdo"]),
    ("q8_infraestructura", "Escala Infraestructura", ["Muy Bueno", "Bueno", "Regular", "Malo"]),
    ("q9_trato", "Calificación Trato", ["Muy respetuoso y humano", "Respetuoso y humano", "Poco respetuoso", "Nada respetuoso"]),
    ("q10_satisfaccion", "Satisfacción General (1 a 5)", [5, 4, 3, 2, 1]),
    ("q11_mejorar", "Principal Aspecto a Mejorar", ["Recepción", "Información entregada", "Trato del personal", "Tiempo de espera", "Comunicación clínica", "Limpieza", "Infraestructura", "Coordinación", "Otro"]),
    ("q12_canal", "Canal de Información Preferido", ["Tik Tok", "Instagram", "Whatsapp", "Facebook", "Radio", "No me interesa recibir información de los Servicios de Urgencia de Lampa", "Otro"]),
]


def json_response(handler, status, data):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def read_json_body(handler):
    length = int(handler.headers.get("Content-Length", 0))
    if length <= 0:
        return {}
    raw = handler.rfile.read(length).decode("utf-8")
    return json.loads(raw) if raw else {}


def get_auth_user(handler, conn):
    auth_header = handler.headers.get("Authorization", "")
    token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
    if not token:
        return None
    payload = verify_token(token)
    if not payload:
        return None
    user = conn.execute(
        "SELECT id, name, email, role, active FROM users WHERE id = ? AND active = 1",
        (payload["user_id"],),
    ).fetchone()
    if not user:
        return None
    centers = [
        dict(r)
        for r in conn.execute(
            """
            SELECT c.id, c.name, c.slug, c.active
            FROM centers c
            JOIN user_centers uc ON uc.center_id = c.id
            WHERE uc.user_id = ?
            ORDER BY c.name
            """,
            (user["id"],),
        ).fetchall()
    ]
    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "centers": centers,
        "center_ids": [c["id"] for c in centers],
    }


def build_where_clause(query, user):
    clauses = []
    params = []

    center_id = query.get("center_id", [""])[0].strip()
    if user["role"] == "center_user":
        allowed = user["center_ids"]
        if not allowed:
            return "1 = 0", []
        if center_id and center_id.isdigit() and int(center_id) in allowed:
            clauses.append("r.center_id = ?")
            params.append(int(center_id))
        else:
            placeholders = ",".join("?" for _ in allowed)
            clauses.append(f"r.center_id IN ({placeholders})")
            params.extend(allowed)
    elif center_id and center_id.isdigit():
        clauses.append("r.center_id = ?")
        params.append(int(center_id))

    date_from = query.get("date_from", [""])[0].strip()
    date_to = query.get("date_to", [""])[0].strip()
    if date_from:
        clauses.append("r.date_chile >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("r.date_chile <= ?")
        params.append(date_to)

    day_of_week = query.get("day_of_week", [""])[0].strip()
    if day_of_week != "" and day_of_week.isdigit():
        clauses.append("r.day_of_week = ?")
        params.append(int(day_of_week))

    hour_from = query.get("hour_from", [""])[0].strip()
    hour_to = query.get("hour_to", [""])[0].strip()
    if hour_from != "" and hour_from.isdigit():
        clauses.append("r.hour_of_day >= ?")
        params.append(int(hour_from))
    if hour_to != "" and hour_to.isdigit():
        clauses.append("r.hour_of_day <= ?")
        params.append(int(hour_to))

    return (" AND ".join(clauses) if clauses else "1 = 1"), params


def pct(count, total):
    return round((count / total) * 100, 2) if total else 0.00


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path.startswith("/api/"):
            self.handle_api_get(path, query)
            return

        rel = path.lstrip("/")
        if rel == "" or rel == "admin" or rel.startswith("encuesta/"):
            rel = "index.html"
        file_path = (PUBLIC_DIR / rel).resolve()
        if not str(file_path).startswith(str(PUBLIC_DIR.resolve())) or not file_path.is_file():
            file_path = PUBLIC_DIR / "index.html"

        mime, _ = mimetypes.guess_type(str(file_path))
        content = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        self.handle_api_post(urlparse(self.path).path)

    def do_PUT(self):
        self.handle_api_put(urlparse(self.path).path)

    def do_DELETE(self):
        self.handle_api_delete(urlparse(self.path).path)

    def handle_api_get(self, path, query):
        conn = get_connection()
        try:
            if path.startswith("/api/centers/public/"):
                slug = path.split("/api/centers/public/", 1)[1].strip("/") or "sapu-lampa"
                row = conn.execute(
                    "SELECT id, name, slug, active FROM centers WHERE slug = ? AND active = 1",
                    (slug,),
                ).fetchone()
                if not row:
                    return json_response(self, 404, {"error": "Centro no encontrado o inactivo"})
                return json_response(self, 200, dict(row))

            if path == "/api/auth/change-password":
                auth_user = get_auth_user(self, conn)
                if not auth_user:
                    return json_response(self, 401, {"error": "No autorizado"})
                new_password = body.get("new_password") or ""
                if len(new_password) < 6:
                    return json_response(self, 400, {"error": "La contraseña debe tener al menos 6 caracteres"})
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), auth_user["id"]))
                conn.commit()
                return json_response(self, 200, {"status": "ok"})

            user = get_auth_user(self, conn)
            if not user:
                return json_response(self, 401, {"error": "No autorizado"})

            if path == "/api/auth/me":
                return json_response(self, 200, {"user": user})

            if path == "/api/admin/backup-now":
                return json_response(self, 200, push_backup_to_github())

            if path == "/api/admin/db-backup":
                if user["role"] != "general_admin":
                    return json_response(self, 403, {"error": "Acceso denegado"})
                data = DB_PATH.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="respaldo_encuesta_cosam_lampa.db"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/api/admin/db-restore":
                import base64
                b64 = body.get("data_b64") or ""
                raw_bytes = base64.b64decode(b64)
                if not raw_bytes.startswith(b"SQLite format 3\x00"):
                    return json_response(self, 400, {"error": "El archivo no es una base de datos SQLite válida."})
                conn.close()
                tmp_path = DB_PATH.with_suffix(".db.tmp")
                tmp_path.write_bytes(raw_bytes)
                tmp_path.replace(DB_PATH)
                return json_response(self, 200, {"status": "ok"})

            if path == "/api/admin/centers":
                if user["role"] == "general_admin":
                    rows = conn.execute("SELECT id, name, slug, active, created_at FROM centers ORDER BY id").fetchall()
                    return json_response(self, 200, {"centers": [dict(r) for r in rows]})
                return json_response(self, 200, {"centers": user["centers"]})

            if path == "/api/admin/users":
                if user["role"] != "general_admin":
                    return json_response(self, 403, {"error": "Acceso denegado"})
                users = [
                    dict(r)
                    for r in conn.execute("SELECT id, name, email, role, active, created_at FROM users ORDER BY id").fetchall()
                ]
                for u in users:
                    u["centers"] = [
                        dict(c)
                        for c in conn.execute(
                            "SELECT c.id, c.name, c.slug FROM centers c JOIN user_centers uc ON uc.center_id = c.id WHERE uc.user_id = ?",
                            (u["id"],),
                        ).fetchall()
                    ]
                return json_response(self, 200, {"users": users})

            if path == "/api/admin/responses":
                where_sql, params = build_where_clause(query, user)
                page = max(1, int(query.get("page", ["1"])[0]))
                limit = min(100, max(1, int(query.get("limit", ["15"])[0])))
                offset = (page - 1) * limit

                total = conn.execute(f"SELECT COUNT(*) FROM responses r WHERE {where_sql}", params).fetchone()[0]
                rows = conn.execute(
                    f"""
                    SELECT r.*, c.name AS center_name
                    FROM responses r
                    JOIN centers c ON c.id = r.center_id
                    WHERE {where_sql}
                    ORDER BY r.id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (*params, limit, offset),
                ).fetchall()

                out = []
                for r in rows:
                    d = dict(r)
                    d["answers"] = json.loads(d["answers_json"])
                    out.append(d)
                return json_response(self, 200, {"total": total, "page": page, "limit": limit, "responses": out})

            if path == "/api/admin/stats":
                where_sql, params = build_where_clause(query, user)
                rows = [
                    dict(r)
                    for r in conn.execute(
                        f"SELECT r.*, c.name AS center_name FROM responses r JOIN centers c ON c.id = r.center_id WHERE {where_sql}",
                        params,
                    ).fetchall()
                ]
                total = len(rows)
                parsed_answers = [json.loads(r["answers_json"]) for r in rows]

                avg_general = round(sum(r["q17_satisfaccion"] for r in rows) / total, 2) if total else 0.00
                positive_count = sum(1 for r in rows if r["q17_satisfaccion"] >= 4)
                positive_pct = pct(positive_count, total)

                weekday_counts = [0] * 7
                hour_counts = [0] * 24
                heatmap = [[0 for _ in range(24)] for _ in range(7)]
                daily_map = {}

                for r in rows:
                    weekday_counts[r["day_of_week"]] += 1
                    hour_counts[r["hour_of_day"]] += 1
                    heatmap[r["day_of_week"]][r["hour_of_day"]] += 1
                    daily_map[r["date_chile"]] = daily_map.get(r["date_chile"], 0) + 1

                peak_day_idx = max(range(7), key=lambda i: weekday_counts[i]) if total else 0
                peak_hour_idx = max(range(24), key=lambda i: hour_counts[i]) if total else 0

                dimensions = []
                for field, label, options in EXCEL_DIMENSIONS:
                    counts = {o: 0 for o in options}
                    for ans in parsed_answers:
                        val = ans.get(field)
                        if val in counts:
                            counts[val] += 1
                    item = {
                        "field": field,
                        "label": label,
                        "items": [
                            {"option": str(o), "count": counts[o], "pct": pct(counts[o], total)}
                            for o in options
                        ],
                    }
                    if isinstance(options[0], int):
                        vals = [ans.get(field, 0) for ans in parsed_answers if isinstance(ans.get(field), int)]
                        item["avg"] = round(sum(vals) / len(vals), 2) if vals else 0.00
                    dimensions.append(item)

                center_comparison = []
                if user["role"] == "general_admin":
                    c_map = {}
                    for r in rows:
                        cn = r["center_name"]
                        if cn not in c_map:
                            c_map[cn] = {"center_name": cn, "count": 0, "sum_general": 0, "positive": 0}
                        c_map[cn]["count"] += 1
                        c_map[cn]["sum_general"] += r["q17_satisfaccion"]
                        if r["q17_satisfaccion"] >= 4:
                            c_map[cn]["positive"] += 1
                    for c in c_map.values():
                        center_comparison.append({
                            "center_name": c["center_name"],
                            "count": c["count"],
                            "avg_general": round(c["sum_general"] / c["count"], 2),
                            "positive_pct": pct(c["positive"], c["count"]),
                        })

                return json_response(
                    self,
                    200,
                    {
                        "kpis": {
                            "total": total,
                            "avg_general": avg_general,
                            "positive_pct": positive_pct,
                            "peak_day": DAYS_ES[peak_day_idx] if total else "Sin datos",
                            "peak_hour": f"{peak_hour_idx:02d}:00" if total else "Sin datos",
                        },
                        "dimensions": dimensions,
                        "by_weekday": [{"day": DAYS_ES[i], "day_index": i, "count": weekday_counts[i], "pct": pct(weekday_counts[i], total)} for i in range(7)],
                        "by_hour": [{"hour": f"{i:02d}:00", "hour_index": i, "count": hour_counts[i], "pct": pct(hour_counts[i], total)} for i in range(24)],
                        "heatmap": heatmap,
                        "timeline": [{"date": k, "count": daily_map[k]} for k in sorted(daily_map.keys())],
                        "center_comparison": center_comparison,
                    },
                )

            if path == "/api/admin/export.csv":
                where_sql, params = build_where_clause(query, user)
                rows = conn.execute(
                    f"SELECT r.*, c.name AS center_name FROM responses r JOIN centers c ON c.id = r.center_id WHERE {where_sql} ORDER BY r.id DESC",
                    params,
                ).fetchall()

                output = io.StringIO()
                output.write("\ufeff")
                writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_MINIMAL)
                headers = ["ID", "Centro de Salud", "Fecha y Hora (Chile)", "Día de la Semana", "Hora"] + [lbl for _, lbl, _ in EXCEL_DIMENSIONS] + ["Aspectos a mejorar (abierta)"]
                writer.writerow(headers)
                for r in rows:
                    ans = json.loads(r["answers_json"])
                    row_vals = [r["id"], r["center_name"], r["created_at_chile"], DAYS_ES[r["day_of_week"]], f"{r['hour_of_day']:02d}:00"]
                    row_vals += [ans.get(f, "") for f, _, _ in EXCEL_DIMENSIONS]
                    row_vals.append(r["q18_abierta"] or "")
                    writer.writerow(row_vals)

                data = output.getvalue().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="encuesta_urgencia_salud_lampa.csv"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            json_response(self, 404, {"error": "Ruta no encontrada"})
        finally:
            conn.close()

    def handle_api_post(self, path):
        conn = get_connection()
        try:
            body = read_json_body(self)

            if path == "/api/responses":
                slug = body.get("center_slug", "sapu-lampa")
                center = conn.execute("SELECT id FROM centers WHERE slug = ? AND active = 1", (slug,)).fetchone()
                if not center:
                    return json_response(self, 404, {"error": "Centro de salud no válido"})

                now_cl = datetime.now(CHILE_TZ)
                created_at_chile = now_cl.strftime("%d-%m-%Y %H:%M:%S")
                date_chile = now_cl.strftime("%Y-%m-%d")
                q17 = int(body.get("q10_satisfaccion") or body.get("q17_satisfaccion") or 0)
                q18 = (body.get("q13_abierta") or body.get("q18_abierta") or "").strip()

                conn.execute(
                    """
                    INSERT INTO responses (
                        center_id, created_at_chile, date_chile, day_of_week, hour_of_day,
                        q17_satisfaccion, q18_abierta, answers_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (center["id"], created_at_chile, date_chile, now_cl.weekday(), now_cl.hour, q17, q18, json.dumps(body, ensure_ascii=False)),
                )
                conn.commit()
                threading.Thread(target=push_backup_to_github, daemon=True).start()
                return json_response(self, 201, {"status": "ok", "created_at_chile": created_at_chile})

            if path == "/api/auth/login":
                email = (body.get("email") or "").strip().lower()
                password = body.get("password") or ""
                user = conn.execute("SELECT * FROM users WHERE email = ? AND active = 1", (email,)).fetchone()
                if not user or not verify_password(password, user["password_hash"]):
                    return json_response(self, 401, {"error": "Correo o contraseña incorrectos"})
                return json_response(self, 200, {"token": create_token({"user_id": user["id"], "role": user["role"]})})

            if path == "/api/auth/change-password":
                auth_user = get_auth_user(self, conn)
                if not auth_user:
                    return json_response(self, 401, {"error": "No autorizado"})
                new_password = body.get("new_password") or ""
                if len(new_password) < 6:
                    return json_response(self, 400, {"error": "La contraseña debe tener al menos 6 caracteres"})
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), auth_user["id"]))
                conn.commit()
                return json_response(self, 200, {"status": "ok"})

            user = get_auth_user(self, conn)
            if not user or user["role"] != "general_admin":
                return json_response(self, 403, {"error": "Acceso denegado"})

            if path == "/api/admin/backup-now":
                return json_response(self, 200, push_backup_to_github())

            if path == "/api/admin/db-backup":
                if user["role"] != "general_admin":
                    return json_response(self, 403, {"error": "Acceso denegado"})
                data = DB_PATH.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="respaldo_encuesta_cosam_lampa.db"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/api/admin/db-restore":
                import base64
                b64 = body.get("data_b64") or ""
                raw_bytes = base64.b64decode(b64)
                if not raw_bytes.startswith(b"SQLite format 3\x00"):
                    return json_response(self, 400, {"error": "El archivo no es una base de datos SQLite válida."})
                conn.close()
                tmp_path = DB_PATH.with_suffix(".db.tmp")
                tmp_path.write_bytes(raw_bytes)
                tmp_path.replace(DB_PATH)
                return json_response(self, 200, {"status": "ok"})

            if path == "/api/admin/centers":
                name = (body.get("name") or "").strip()
                slug = (body.get("slug") or "").strip().lower()
                conn.execute("INSERT INTO centers (name, slug, active) VALUES (?, ?, ?)", (name, slug, 1 if body.get("active", True) else 0))
                conn.commit()
                return json_response(self, 201, {"status": "ok"})

            if path == "/api/admin/users":
                name = (body.get("name") or "").strip()
                email = (body.get("email") or "").strip().lower()
                password = body.get("password") or ""
                role = body.get("role", "center_user")
                center_ids = body.get("center_ids", [])
                if not name or not email or len(password) < 6:
                    return json_response(self, 400, {"error": "Datos inválidos o contraseña menor a 6 caracteres"})
                cur = conn.execute(
                    "INSERT INTO users (name, email, password_hash, role, active) VALUES (?, ?, ?, ?, 1)",
                    (name, email, hash_password(password), role),
                )
                uid = cur.lastrowid
                for cid in center_ids:
                    conn.execute("INSERT OR IGNORE INTO user_centers (user_id, center_id) VALUES (?, ?)", (uid, int(cid)))
                conn.commit()
                return json_response(self, 201, {"status": "ok", "id": uid})

            json_response(self, 404, {"error": "Ruta no encontrada"})
        except Exception as e:
            json_response(self, 500, {"error": str(e)})
        finally:
            conn.close()

    def handle_api_put(self, path):
        conn = get_connection()
        try:
            if path == "/api/auth/change-password":
                auth_user = get_auth_user(self, conn)
                if not auth_user:
                    return json_response(self, 401, {"error": "No autorizado"})
                new_password = body.get("new_password") or ""
                if len(new_password) < 6:
                    return json_response(self, 400, {"error": "La contraseña debe tener al menos 6 caracteres"})
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), auth_user["id"]))
                conn.commit()
                return json_response(self, 200, {"status": "ok"})

            user = get_auth_user(self, conn)
            if not user or user["role"] != "general_admin":
                return json_response(self, 403, {"error": "Acceso denegado"})
            body = read_json_body(self)
            if path.startswith("/api/admin/centers/"):
                cid = int(path.split("/api/admin/centers/", 1)[1])
                conn.execute("UPDATE centers SET name = ?, active = ? WHERE id = ?", (body["name"].strip(), 1 if body["active"] else 0, cid))
                conn.commit()
                return json_response(self, 200, {"status": "ok"})
            json_response(self, 404, {"error": "Ruta no encontrada"})
        finally:
            conn.close()

    def handle_api_delete(self, path):
        conn = get_connection()
        try:
            if path == "/api/auth/change-password":
                auth_user = get_auth_user(self, conn)
                if not auth_user:
                    return json_response(self, 401, {"error": "No autorizado"})
                new_password = body.get("new_password") or ""
                if len(new_password) < 6:
                    return json_response(self, 400, {"error": "La contraseña debe tener al menos 6 caracteres"})
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), auth_user["id"]))
                conn.commit()
                return json_response(self, 200, {"status": "ok"})

            user = get_auth_user(self, conn)
            if not user or user["role"] != "general_admin":
                return json_response(self, 403, {"error": "Acceso denegado"})
            if path.startswith("/api/admin/users/"):
                uid = int(path.split("/api/admin/users/", 1)[1])
                if uid == user["id"]:
                    return json_response(self, 400, {"error": "No puedes eliminar tu propio usuario activo"})
                conn.execute("DELETE FROM users WHERE id = ?", (uid,))
                conn.commit()
                return json_response(self, 200, {"status": "ok"})
            json_response(self, 404, {"error": "Ruta no encontrada"})
        finally:
            conn.close()


if __name__ == "__main__":
    init_db()
    restore_from_backup_if_empty()
    start_backup_scheduler()
    port = int(os.environ.get("PORT", 3001))
    print(f"Servidor Urgencias Salud Lampa escuchando en http://127.0.0.1:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), RequestHandler).serve_forever()
