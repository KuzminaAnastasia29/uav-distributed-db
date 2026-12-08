import random
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="UAV Distributed DB System")

# НАСТРОЙКИ ПОДКЛЮЧЕНИЯ К POSTGRESQL
DB_CONFIG = {
    "dbname": "uav_ddb",
    "user": "postgres",
    "password": "nastya2901",  # <-- ЗАМЕНИ НА СВОЙ ПАРОЛЬ
    "host": "localhost",
    "port": "5432",
}

# Состояние сети для имитации потери связи
NODE_NETWORK_STATE = {
    "node_north": True,  # True = Online, False = Offline
    "node_south": True,
}


def get_conn():
    return psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)


class ActionCreate(BaseModel):
    incident_id: str
    operator_id: int
    unit_id: int
    decision_text: str


class ActionStatusUpdate(BaseModel):
    execution_status: str


def process_observation_to_central(cur, obs, node_name: str):
    """Объединение наблюдения в трассу, классификация и создание инцидента."""
    # Ищем существующую трассу поблизости (в пределах ~0.05 градуса)
    cur.execute(
        """
        SELECT track_id, avg_confidence, observations_count
        FROM central_command.track
        WHERE ABS(last_lat - %s) < 0.05 AND ABS(last_lon - %s) < 0.05
        ORDER BY created_at DESC LIMIT 1
        """,
        (obs["lat"], obs["lon"]),
    )
    track = cur.fetchone()

    if track:
        new_count = track["observations_count"] + 1
        new_conf = round(
            (float(track["avg_confidence"]) * track["observations_count"] + float(obs["confidence"])) / new_count,
            2,
        )
        cur.execute(
            """
            UPDATE central_command.track
            SET avg_confidence = %s, last_lat = %s, last_lon = %s, observations_count = %s
            WHERE track_id = %s
            """,
            (new_conf, obs["lat"], obs["lon"], new_count, track["track_id"]),
        )
        track_id = track["track_id"]
    else:
        # Классификация и оценка опасности
        sig = obs["raw_signature"]
        conf = float(obs["confidence"])
        if sig == "FIXED_WING" and conf >= 0.75:
            obj_class, danger, measure = "Ударний БПЛА (літакового типу)", "CRITICAL", "Негайне залучення ППО / МВГ"
        elif sig == "QUADCOPTER":
            obj_class, danger, measure = "Розвідувальний коптер", "HIGH", "Подавлення засобами РЕБ"
        else:
            obj_class, danger, measure = "Неідентифікований БПЛА", "MEDIUM", "Додатковий супровід та ідентифікація"

        cur.execute(
            """
            INSERT INTO central_command.track (object_class, avg_confidence, last_lat, last_lon)
            VALUES (%s, %s, %s, %s) RETURNING track_id
            """,
            (obj_class, conf, obs["lat"], obs["lon"]),
        )
        track_id = cur.fetchone()["track_id"]

        cur.execute(
            """
            INSERT INTO central_command.incident (track_id, danger_level, proposed_measure)
            VALUES (%s, %s, %s)
            """,
            (track_id, danger, measure),
        )

    # Сохраняем реплицированное наблюдение в центре
    cur.execute(
        """
        INSERT INTO central_command.replicated_observation
            (observation_id, source_node, track_id, lat, lon, confidence, observed_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (observation_id) DO NOTHING
        """,
        (obs["observation_id"], node_name, track_id, obs["lat"], obs["lon"], obs["confidence"], obs["observed_at"]),
    )


@app.get("/api/state")
def get_full_state():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM node_north.local_observation ORDER BY observed_at DESC LIMIT 10")
        north_obs = cur.fetchall()

        cur.execute("SELECT * FROM node_south.local_observation ORDER BY observed_at DESC LIMIT 10")
        south_obs = cur.fetchall()

        cur.execute(
            """
            SELECT i.incident_id, i.danger_level, i.proposed_measure, i.status, i.created_at,
                   t.object_class, t.avg_confidence, t.observations_count, t.last_lat, t.last_lon
            FROM central_command.incident i
            JOIN central_command.track t ON i.track_id = t.track_id
            ORDER BY i.created_at DESC
            """
        )
        incidents = cur.fetchall()

        cur.execute(
            """
            SELECT a.action_id, a.incident_id, a.decision_text, a.execution_status, a.updated_at,
                   o.full_name AS operator_name, u.unit_name
            FROM central_command.response_action a
            JOIN central_command.operator o ON a.operator_id = o.operator_id
            JOIN central_command.response_unit u ON a.unit_id = u.unit_id
            ORDER BY a.updated_at DESC
            """
        )
        actions = cur.fetchall()

        cur.execute("SELECT * FROM central_command.operator")
        operators = cur.fetchall()

        cur.execute("SELECT * FROM central_command.response_unit")
        units = cur.fetchall()

    return {
        "network": NODE_NETWORK_STATE,
        "node_north": north_obs,
        "node_south": south_obs,
        "incidents": incidents,
        "actions": actions,
        "operators": operators,
        "units": units,
    }


@app.post("/api/nodes/{node_name}/toggle")
def toggle_node_network(node_name: str):
    if node_name not in NODE_NETWORK_STATE:
        raise HTTPException(status_code=404, detail="Unknown node")
    NODE_NETWORK_STATE[node_name] = not NODE_NETWORK_STATE[node_name]
    return {"node": node_name, "online": NODE_NETWORK_STATE[node_name]}


@app.post("/api/nodes/{node_name}/detect")
def generate_detection(node_name: str):
    if node_name not in NODE_NETWORK_STATE:
        raise HTTPException(status_code=404, detail="Unknown node")

    # Имитация координат (Киевская область)
    lat = round(50.45 + random.uniform(-0.04, 0.04), 6)
    lon = round(30.52 + random.uniform(-0.04, 0.04), 6)
    alt = random.randint(150, 1200)
    speed = random.randint(45, 185)
    sig = random.choice(["FIXED_WING", "QUADCOPTER", "UNKNOWN"])
    conf = round(random.uniform(0.60, 0.99), 2)

    is_online = NODE_NETWORK_STATE[node_name]
    sync_status = "SYNCED" if is_online else "PENDING"

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            INSERT INTO {node_name}.local_observation
                (lat, lon, altitude_m, speed_kmh, raw_signature, confidence, sync_status)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (lat, lon, alt, speed, sig, conf, sync_status),
        )
        obs = cur.fetchone()

        # Если узел Online — сразу отправляем в центр
        if is_online:
            process_observation_to_central(cur, obs, node_name)
        conn.commit()

    return {"status": "ok", "synced": is_online, "observation": obs}


@app.post("/api/sync")
def sync_all_online_nodes():
    synced_count = 0
    with get_conn() as conn, conn.cursor() as cur:
        for node_name, is_online in NODE_NETWORK_STATE.items():
            if not is_online:
                continue
            cur.execute(
                f"SELECT * FROM {node_name}.local_observation WHERE sync_status = 'PENDING' ORDER BY observed_at"
            )
            pending_rows = cur.fetchall()
            for obs in pending_rows:
                process_observation_to_central(cur, obs, node_name)
                cur.execute(
                    f"UPDATE {node_name}.local_observation SET sync_status = 'SYNCED' WHERE observation_id = %s",
                    (obs["observation_id"],),
                )
                synced_count += 1
        conn.commit()
    return {"synced_records": synced_count}


@app.post("/api/actions")
def create_action(payload: ActionCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO central_command.response_action (incident_id, operator_id, unit_id, decision_text)
            VALUES (%s, %s, %s, %s)
            """,
            (payload.incident_id, payload.operator_id, payload.unit_id, payload.decision_text),
        )
        cur.execute(
            "UPDATE central_command.incident SET status = 'IN_PROGRESS' WHERE incident_id = %s",
            (payload.incident_id,),
        )
        conn.commit()
    return {"status": "assigned"}


@app.patch("/api/actions/{action_id}")
def update_action_status(action_id: str, payload: ActionStatusUpdate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE central_command.response_action
            SET execution_status = %s, updated_at = CURRENT_TIMESTAMP
            WHERE action_id = %s RETURNING incident_id
            """,
            (payload.execution_status, action_id),
        )
        row = cur.fetchone()
        if row and payload.execution_status == "COMPLETED":
            cur.execute(
                "UPDATE central_command.incident SET status = 'RESOLVED' WHERE incident_id = %s",
                (row["incident_id"],),
            )
        conn.commit()
    return {"status": "updated"}


app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def serve_ui():
    return FileResponse("static/index.html")