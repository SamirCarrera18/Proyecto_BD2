"""Ventas en tres servidores. Preparación, carga normal/caliente, caída real y recuperación."""

import argparse
import json
import random
import re
from pathlib import Path
from uuid import uuid4

import psycopg2

from comun import SEED, conectar, entorno, escalar, fila, guardar, medir

NODOS = "ABC"
RTT = {"AB": 20, "AC": 40, "BC": 25}
ESTRATEGIAS = ("region", "hash")
ESQUEMA = Path(__file__).with_name("fragmentos.sql").read_text(encoding="utf8")
RANGO = """SELECT count(*), coalesce(sum(d.cantidad*x.centimos),0)
           FROM pedido p JOIN cliente c ON c.id=p.cliente_id
           JOIN detalle d ON d.pedido_id=p.id JOIN producto x ON x.id=d.producto_id
           WHERE c.region_id=%s AND p.id BETWEEN %s AND %s"""
PUNTO = """SELECT p.id, d.cantidad*x.centimos FROM pedido p
           JOIN detalle d ON d.pedido_id=p.id JOIN producto x ON x.id=d.producto_id
           WHERE p.id=%s"""


def shard(estrategia, k):
    return (k - 1) % 3 if estrategia == "region" else ((k * 2654435761) % 4294967296) % 3


def importe(k):
    return (1 + (k - 1) % 5) * (100 + 7 * (1 + (k - 1) % 128))


def nombre(estado, estrategia):
    token = estado["id"]
    if not re.fullmatch(r"[0-9a-f]{12}", token) or estrategia not in ESTRATEGIAS:
        raise ValueError("Identificador de ensayo inválido")
    return f"bd2_{token}_{estrategia}"


def usar(cur, estado, estrategia):
    cur.execute("SET search_path TO " + nombre(estado, estrategia) + ",public")


def preparar(ruta, n, conexiones):
    ruta.mkdir(parents=True, exist_ok=True)
    estado = {"id": uuid4().hex[:12], "n": n, "semilla": SEED, "repeticiones": 5}
    # Cada corrida recibe su propio esquema. El archivo exclusivo evita sobrescribir otra corrida.
    with (ruta / "ensayo.json").open("x", encoding="utf8") as f:
        json.dump(estado, f, indent=2)
    inventario = []
    for estrategia in ESTRATEGIAS:
        total = 0
        for i, (nodo, conn) in enumerate(conexiones.items()):
            with conn.cursor() as c:
                c.execute("BEGIN")
                c.execute("CREATE EXTENSION IF NOT EXISTS ttree")
                c.execute("CREATE SCHEMA " + nombre(estado, estrategia))
                usar(c, estado, estrategia)
                c.execute(ESQUEMA)
                expresion = (
                    "({k}-1)%3" if estrategia == "region" else "(({k}::bigint*2654435761)%4294967296)%3"
                )
                filtro = expresion.format(k="g")
                c.execute(f"""INSERT INTO pedido(id,cliente_id) SELECT g, 1+(g-1)%3000
                              FROM generate_series(1,{n}) g WHERE {filtro}={i}""")
                c.execute("""INSERT INTO detalle SELECT id,1+(id-1)%128,1+(id-1)%5 FROM pedido""")
                for t in ("pedido", "detalle", "region", "cliente", "producto"):
                    c.execute("ANALYZE " + t)
                c.execute(f"""SELECT count(*), count(*) FILTER (WHERE {expresion.format(k="p.id")} <> {i}),
                             sum(p.id::bigint) FROM pedido p""")
                cuenta, mal, suma = c.fetchone()
                if mal or cuenta != escalar(c, "SELECT count(*) FROM detalle"):
                    raise ValueError("Fragmentación o detalle incompleto")
                firmas = {}
                for tabla in ("region", "cliente", "producto"):
                    firmas[tabla] = escalar(
                        c, f"SELECT md5(string_agg(row_to_json(t)::text,',' ORDER BY id)) FROM {tabla} t"
                    )
                if inventario and firmas != inventario[0]["replicas_md5"]:
                    raise ValueError("Copias de catálogos diferentes")
                inventario.append(
                    dict(
                        estrategia=estrategia,
                        nodo=nodo,
                        pedidos=cuenta,
                        suma_ids=int(suma),
                        replicas_md5=firmas,
                    )
                )
                total += cuenta
                c.execute("COMMIT")
                guardar(ruta, f"entorno_{nodo}.json", entorno(c))
        if (
            total != n
            or sum(r["suma_ids"] for r in inventario if r["estrategia"] == estrategia)
            != n * (n + 1) // 2
        ):
            raise ValueError("Reconstrucción incompleta")
    guardar(ruta, "inventario.json", inventario)
    (ruta / "PREPARADO").touch()


def indice_local(ruta, estado, conexiones):
    for estrategia in ESTRATEGIAS:
        for i, (nodo, conn) in enumerate(conexiones.items()):
            rng = random.Random(SEED + i)
            keys = []
            while len(keys) < 1000:
                k = rng.randint(1, estado["n"])
                if shard(estrategia, k) == i:
                    keys.append(k)
            with conn.cursor() as c:
                usar(c, estado, estrategia)
                for rep in range(1, 6):
                    c.execute("BEGIN")
                    _, build = medir(escalar, c, "SELECT ttree_build('pedido','id')")
                    queries = dict(
                        bt="""SELECT count(*) FROM unnest(%s::int[]) q(k)
                               WHERE EXISTS(SELECT 1 FROM pedido WHERE id=k OFFSET 0)""",
                        tt="SELECT count(*) FROM unnest(%s::int[]) q(k) WHERE ttree_contains(k)",
                    )
                    for modo in ("bt", "tt") if rep % 2 else ("tt", "bt"):
                        cuenta, ms = medir(escalar, c, queries[modo], (keys,))
                        if cuenta != len(keys):
                            raise ValueError("Consulta local incorrecta")
                        fila(
                            ruta / "indice_local.csv",
                            dict(
                                estrategia=estrategia,
                                nodo=nodo,
                                rep=rep,
                                modo=modo,
                                consultas=len(keys),
                                ms=ms,
                                construir_tt_ms=build,
                            ),
                        )
                    c.execute("COMMIT")


def traza(n, caliente, rep):
    rng = random.Random(SEED + rep)
    tipos = (
        ["puntual"] * 35 + ["regional"] * 20 + ["global"] * 5 + ["catalogo"] * 10 + ["escritura"] * 30
    )
    rng.shuffle(tipos)
    origenes = list(("A" * 80 + "B" * 10 + "C" * 10) if caliente else ("ABC" * 33 + "A"))
    rng.shuffle(origenes)
    ops = []
    for op, origen in zip(tipos, origenes):
        region = NODOS.index(origen)
        k = rng.randrange(region + 1, n + 1, 3)
        ops.append((op, origen, k))
    return ops


def plan(op, origen, k, n, estrategia):
    region = NODOS.index(origen)
    if op == "catalogo":
        p = 1 + (k - 1) % 128
        return [origen], "SELECT centimos FROM producto WHERE id=%s", (p,), (100 + 7 * p,)
    destino = NODOS[shard(estrategia, k)]
    if op == "escritura":
        return [destino], "UPDATE pedido SET revisado=true WHERE id=%s RETURNING id", (k,), (k,)
    if op == "puntual":
        return [destino], PUNTO, (k,), (k, importe(k))
    hi = min(n, k + 2999)
    if op == "global":
        ids = range(k, hi + 1)
        sql = RANGO.replace("c.region_id=%s AND ", "")
        return list(NODOS), sql, (k, hi), (len(ids), sum(map(importe, ids)))
    ids = range(k, hi + 1, 3)
    destinos = [origen] if estrategia == "region" else list(NODOS)
    return destinos, RANGO, (region, k, hi), (len(ids), sum(map(importe, ids)))


def payload(op, args):
    return len(json.dumps([op, *args], separators=(",", ":")).encode("utf8"))


def ejecutar(cur, sql, args):
    cur.execute(sql, args)
    return cur.fetchone()


def probar(ruta, estado, escenario, conexiones):
    tocados = {s: {n: set() for n in conexiones} for s in ESTRATEGIAS}
    output = ruta / f"{escenario}.csv"
    if output.exists():
        raise FileExistsError(f"Ya existe {output}. Use una carpeta de ensayo nueva.")
    for rep in range(1, 6):
        ops = traza(estado["n"], escenario == "caliente", rep)
        for estrategia in ESTRATEGIAS if rep % 2 else ESTRATEGIAS[::-1]:
            cursores = {n: conn.cursor() for n, conn in conexiones.items()}
            try:
                for c in cursores.values():
                    usar(c, estado, estrategia)
                for num, (op, origen, k) in enumerate(ops, 1):
                    destinos, sql, args, esperado = plan(op, origen, k, estado["n"], estrategia)
                    estado_op = "ok"
                    if origen not in conexiones:
                        estado_op = "origen_caido"
                    elif any(d not in conexiones for d in destinos):
                        estado_op = "fragmento_caido"
                    ms = rtt = octetos = viajes = 0
                    respuestas = []
                    if estado_op == "ok":
                        for d in destinos:
                            respuesta, t = medir(ejecutar, cursores[d], sql, args)
                            respuestas.append(respuesta)
                            ms += t
                            if d != origen:
                                rtt += RTT["".join(sorted([d, origen]))]
                                viajes += 1
                                octetos += payload(op, args) + payload("respuesta", respuesta)
                        valor = (
                            tuple(map(sum, zip(*respuestas)))
                            if op in ("regional", "global")
                            else respuestas[0]
                        )
                        if valor != esperado:
                            raise ValueError(f"{estrategia} {op}: {valor} != {esperado}")
                        if op == "escritura":
                            tocados[estrategia][destinos[0]].add(k)
                    fila(
                        output,
                        dict(
                            rep=rep,
                            estrategia=estrategia,
                            num=num,
                            op=op,
                            origen=origen,
                            id=k,
                            destinos="".join(destinos),
                            estado=estado_op,
                            remotos=viajes,
                            bytes_logicos=octetos,
                            ms_sql=ms,
                            rtt_ms=rtt,
                            ms_modelo=ms + rtt,
                        ),
                    )
                for d, keys in tocados[estrategia].items():
                    if keys:
                        c = cursores[d]
                        c.execute(
                            "UPDATE pedido SET revisado=false WHERE revisado AND id=ANY(%s)",
                            (list(keys),),
                        )
                        if c.rowcount != len(keys):
                            raise ValueError("Escritura no persistida")
                        keys.clear()
            finally:
                for c in cursores.values():
                    c.close()
    (ruta / f"OK_{escenario}").touch()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fase", choices=["preparar", "medir", "caida", "recuperar"])
    p.add_argument("carpeta", type=Path)
    p.add_argument("--rapido", action="store_true", help="Prepara 12 000 pedidos para una demostración")
    a = p.parse_args()
    conexiones = {}
    try:
        for nodo in NODOS:
            try:
                conexiones[nodo] = conectar(nodo)
            except psycopg2.OperationalError:
                if a.fase != "caida" or nodo != "C":
                    raise
        if a.fase == "caida" and "C" in conexiones:
            raise RuntimeError("C sigue disponible. Detenga solo el servicio nodo-c de este ensayo.")
        if a.fase == "preparar":
            preparar(a.carpeta, 12000 if a.rapido else 1000000, conexiones)
        else:
            if not (a.carpeta / "PREPARADO").is_file():
                raise ValueError("Falta completar la preparación del ensayo")
            estado = json.loads((a.carpeta / "ensayo.json").read_text())
            if a.fase == "medir":
                indice_local(a.carpeta, estado, conexiones)
                for escenario in ("normal", "caliente"):
                    probar(a.carpeta, estado, escenario, conexiones)
            elif a.fase == "caida":
                probar(a.carpeta, estado, "caida", conexiones)
            else:
                inventario = json.loads((a.carpeta / "inventario.json").read_text())
                for row in inventario:
                    with conexiones[row["nodo"]].cursor() as c:
                        usar(c, estado, row["estrategia"])
                        c.execute("SELECT count(*), count(*) FILTER (WHERE revisado) FROM pedido")
                        if c.fetchone() != (row["pedidos"], 0):
                            raise ValueError("Estado restaurado inconsistente")
                (a.carpeta / "RECUPERADO").touch()
        print(a.fase, a.carpeta, flush=True)
    finally:
        for conn in conexiones.values():
            conn.close()


if __name__ == "__main__":
    main()
