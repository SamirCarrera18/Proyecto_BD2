"""Punto de entrada en el equipo anfitrión. Solo requiere Python 3 y Docker Compose v2."""

import argparse
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def compose(*args):
    subprocess.run(["docker", "compose", "-f", "compose.etapa2.yaml", *args], cwd=ROOT, check=True)


def ejecutar(*args):
    compose("exec", "-T", "nodo-a", *args)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rapido", action="store_true", help="Mismo circuito con tamaños de demostración")
    args = p.parse_args()
    sello = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    directorio = f"resultados/{'demo' if args.rapido else 'completo'}_{sello}"
    opciones = ["--rapido"] if args.rapido else []
    (ROOT / "ejecuciones").mkdir(exist_ok=True)
    compose("build", "nodo-a")
    compose("up", "-d", "--wait", "--pull", "never")
    ejecutar(
        "psql",
        "-X",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "proyecto",
        "-d",
        "proyecto",
        "-f",
        "tests/test_pg.sql",
    )
    ejecutar("env", "BD2_SALIDA=" + directorio, "python3", "etapa2/indices.py", *opciones)
    carpeta = directorio + "/distribucion"

    def fase(accion, *extras):
        ejecutar("python3", "etapa2/distribucion.py", accion, carpeta, *extras)

    fase("preparar", *opciones)
    fase("medir")
    try:
        compose("stop", "nodo-c")
        fase("caida")
    finally:
        compose("up", "-d", "--wait", "--pull", "never", "nodo-c")
    fase("recuperar")
    ejecutar("python3", "etapa2/resumir.py", directorio)
    print("Resultados:", ROOT / "ejecuciones" / Path(directorio).name)


if __name__ == "__main__":
    main()
