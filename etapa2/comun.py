"""Configuración y registro comunes a ambos experimentos."""

import csv
import json
import os
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

SEED = 20260911


def conectar(nodo="A"):
    dsn = os.getenv(
        "BD2_" + nodo, f"host=nodo-{nodo.lower()} dbname=proyecto user=proyecto password=proyecto_local"
    )
    conn = psycopg2.connect(dsn, connect_timeout=4)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SET jit = off")
        cur.execute("SET max_parallel_workers_per_gather = 0")
        cur.execute("SET work_mem = '64MB'")
    return conn


def escalar(cur, sql, args=None):
    cur.execute(sql, args)
    return cur.fetchone()[0]


def medir(func, *args):
    inicio = time.perf_counter_ns()
    valor = func(*args)
    return valor, (time.perf_counter_ns() - inicio) / 1e6


def carpeta(tipo, perfil):
    ruta = Path(os.getenv("BD2_SALIDA", "resultados")) / (
        tipo + "_" + perfil + "_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    )
    ruta.mkdir(parents=True)
    return ruta


def guardar(ruta, nombre, datos):
    (ruta / nombre).write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf8")


def fila(ruta, valores):
    existe = ruta.exists()
    with ruta.open("a", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(valores))
        if not existe:
            w.writeheader()
        w.writerow(valores)


def entorno(cur):
    cur.execute("""SELECT name, setting, unit FROM pg_settings WHERE name IN
        ('server_version','shared_buffers','work_mem','jit','max_parallel_workers_per_gather',
         'effective_cache_size','random_page_cost','fsync','synchronous_commit','block_size','io_method')""")
    return dict(
        postgres={k: f"{v} {u or ''}".strip() for k, v, u in cur.fetchall()},
        sistema=platform.platform(),
        python=platform.python_version(),
        cpus_visibles=os.cpu_count(),
        despliegue=os.getenv("BD2_ENTORNO", "Docker Compose (tres servicios Linux)"),
        semilla=SEED,
        version=escalar(cur, "SELECT version()"),
    )
