import json
import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from db import get_connection, init_db

CHILE_TZ = ZoneInfo("America/Santiago")


def seed_demo():
    init_db()
    conn = get_connection()
    centers = conn.execute("SELECT id, name FROM centers WHERE active = 1").fetchall()
    if not centers:
        return

    now = datetime.now(CHILE_TZ)
    comentarios = [
        "Muy buena atención en urgencias, rápidos en el triage.",
        "Todo limpio y personal muy amable.",
        "Se agradece la claridad del médico al explicar el tratamiento.",
        "",
        "",
        "Mejorar los tiempos de espera en horario nocturno."
    ]

    for _ in range(45):
        c = random.choice(centers)
        days_ago = random.randint(0, 13)
        hour = random.choices([2, 8, 10, 12, 15, 18, 20, 22], weights=[5, 10, 15, 14, 16, 18, 14, 8])[0]
        dt = (now - timedelta(days=days_ago)).replace(hour=hour, minute=random.randint(0, 59), second=0)
        q10 = random.choices([5, 4, 3, 2, 1], weights=[45, 35, 12, 5, 3])[0]
        q13 = random.choice(comentarios)
        ans = {
            "q1_usted_es": random.choice(["Paciente", "Acompañante"]),
            "q2_servicio": c["name"],
            "q3_horario": random.choice(["Mañana (08:00 - 12:00)", "Tarde (12:01 - 18:00)", "Noche (18:01 - 23:59)", "Madrugada (00:00 - 07:59)"]),
            "q4_bienvenida": random.choices(["Muy Bueno", "Bueno", "Regular", "Malo", "No Corresponde"], weights=[45, 40, 10, 3, 2])[0],
            "q5_triage": random.choices(["Si", "No", "No recuerdo"], weights=[75, 15, 10])[0],
            "q6_atencion_clinica": random.choices(["Muy Bueno", "Bueno", "Regular", "Malo", "No tuve contacto"], weights=[48, 38, 9, 3, 2])[0],
            "q7_acuerdo": random.choices(["Muy de acuerdo", "De acuerdo", "Desacuerdo", "Muy en desacuerdo"], weights=[45, 40, 10, 5])[0],
            "q8_infraestructura": random.choices(["Muy Bueno", "Bueno", "Regular", "Malo"], weights=[42, 40, 14, 4])[0],
            "q9_trato": random.choices(["Muy respetuoso y humano", "Respetuoso y humano", "Poco respetuoso", "Nada respetuoso"], weights=[50, 40, 7, 3])[0],
            "q10_satisfaccion": q10,
            "q11_mejorar": random.choice(["Recepción", "Información entregada", "Trato del personal", "Tiempo de espera", "Comunicación clínica", "Limpieza", "Infraestructura", "Coordinación", "Otro"]),
            "q12_canal": random.choice(["Whatsapp", "Instagram", "Facebook", "Tik Tok", "Radio"]),
            "q13_abierta": q13,
        }
        conn.execute(
            """
            INSERT INTO responses (
                center_id, created_at_chile, date_chile, day_of_week, hour_of_day,
                q17_satisfaccion, q18_abierta, answers_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (c["id"], dt.strftime("%d-%m-%Y %H:%M:%S"), dt.strftime("%Y-%m-%d"), dt.weekday(), dt.hour, q10, q13, json.dumps(ans, ensure_ascii=False)),
        )

    conn.commit()
    conn.close()
    print("Datos de prueba insertados correctamente (45 respuestas de Urgencias Salud Lampa).")


if __name__ == "__main__":
    seed_demo()
