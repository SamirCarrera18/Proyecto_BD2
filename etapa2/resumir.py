"""Resume una carpeta completa y rechaza corridas parciales. Solo biblioteca estándar."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median


def leer(archivo):
    with archivo.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def escribir(archivo, filas):
    with archivo.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)


def grupos(filas, campos):
    g = defaultdict(list)
    for f in filas:
        g[tuple(f[c] for c in campos)].append(f)
    return g


def resumen_indices(ruta):
    f = list(ruta.glob("indices*" + "/COMPLETO"))
    if len(f) != 1:
        raise ValueError("Se espera una sola matriz de índices completa en esta carpeta")
    idx = f[0].parent
    conf = json.loads((idx / "entorno.json").read_text())
    raw = leer(idx / "indices.csv")
    grupos_idx = grupos(raw, ["familia", "n", "modo", "operacion"])
    if len(grupos_idx) != 3 * len(conf["tamanos"]) * 3 * 6:
        raise ValueError("Matriz incompleta")
    salida = []
    for (familia, n, modo, op), filas in grupos_idx.items():
        if sorted(int(f["rep"]) for f in filas) != [1, 2, 3, 4, 5]:
            raise ValueError("Faltan repeticiones")
        tiempo = median(float(f["ms"]) for f in filas)
        cant = int(filas[0]["cantidad"])
        salida.append(
            dict(
                familia=familia,
                n=n,
                modo=modo,
                operacion=op,
                cantidad=cant,
                mediana_ms=round(tiempo, 6),
                us_por_operacion=round(1000 * tiempo / cant, 6),
                mib_indice=round(median(int(f["bytes_indice"]) for f in filas) / 2**20, 4),
            )
        )
    escribir(ruta / "medianas_indices.csv", salida)


def resumen_distribuido(ruta):
    rutas = list(ruta.glob("distribucion*/RECUPERADO"))
    if len(rutas) != 1:
        raise ValueError("Falta la verificación de recuperación")
    d = rutas[0].parent
    resumen = []
    por_op = []
    for escenario in ("normal", "caliente", "caida"):
        if not (d / ("OK_" + escenario)).is_file():
            raise ValueError("Fase incompleta: " + escenario)
        raw = leer(d / (escenario + ".csv"))
        grupos_dist = grupos(raw, ["estrategia", "rep"])
        if len(grupos_dist) != 10:
            raise ValueError("Faltan estrategias o repeticiones")
        pares = grupos(raw, ["rep", "num"])
        for par in pares.values():
            if len(par) != 2 or any(par[0][k] != par[1][k] for k in ("op", "origen", "id")):
                raise ValueError("Trazas diferentes entre estrategias")
        for (estrategia, rep), filas in grupos_dist.items():
            if Counter(f["op"] for f in filas) != {
                "puntual": 35,
                "regional": 20,
                "global": 5,
                "catalogo": 10,
                "escritura": 30,
            }:
                raise ValueError("Mezcla de operaciones incorrecta")
            for op, lote in [("todas", filas)] + [(k[0], v) for k, v in grupos(filas, ["op"]).items()]:
                ok = [f for f in lote if f["estado"] == "ok"]
                destinos = "".join(f["destinos"] for f in ok)
                resumen_op = dict(
                    escenario=escenario,
                    estrategia=estrategia,
                    rep=rep,
                    op=op,
                    completadas=len(ok),
                    intentadas=len(lote),
                    remotos=sum(int(f["remotos"]) for f in ok),
                    bytes_logicos=sum(int(f["bytes_logicos"]) for f in ok),
                    ms_sql=sum(float(f["ms_sql"]) for f in ok),
                    ms_modelo=sum(float(f["ms_modelo"]) for f in ok),
                    llamadas_A=destinos.count("A"),
                    llamadas_B=destinos.count("B"),
                    llamadas_C=destinos.count("C"),
                )
                por_op.append(resumen_op)
    for (escenario, estrategia, op), filas in grupos(por_op, ["escenario", "estrategia", "op"]).items():
        valores = {
            k: round(median(f[k] for f in filas), 4)
            for k in filas[0]
            if k not in ("escenario", "estrategia", "rep", "op")
        }
        resumen.append(dict(escenario=escenario, estrategia=estrategia, op=op, **valores))
    escribir(ruta / "medianas_distribucion.csv", resumen)
    escribir(ruta / "lotes_distribucion.csv", por_op)
    locales = []
    for (s, n, m), filas in grupos(leer(d / "indice_local.csv"), ["estrategia", "nodo", "modo"]).items():
        if sorted(int(f["rep"]) for f in filas) != list(range(1, 6)):
            raise ValueError("Sondeo local incompleto")
        locales.append(
            dict(
                estrategia=s,
                nodo=n,
                modo=m,
                consultas=int(filas[0]["consultas"]),
                ms=round(median(float(f["ms"]) for f in filas), 4),
                construir_tt_ms=round(median(float(f["construir_tt_ms"]) for f in filas), 4),
            )
        )
    escribir(ruta / "medianas_indice_local.csv", locales)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("carpeta", type=Path)
    ruta = p.parse_args().carpeta
    resumen_indices(ruta)
    resumen_distribuido(ruta)
    print("Medianas verificadas:", ruta)
