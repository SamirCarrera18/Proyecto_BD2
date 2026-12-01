"""W1–W4 para el T-Tree del parcial. Los tres caminos responden a los mismos lotes."""

import argparse
import bisect
import io
import random

from comun import SEED, carpeta, conectar, entorno, escalar, fila, guardar, medir


def generar(n, familia, q, nr):
    rng = random.Random(SEED + n)
    if familia == "D1":
        claves = list(range(1, n + 1))
        extras = list(range(n + 1, n + n // 10 + 1))
    else:
        muestra = rng.sample(range(1, 2 * n + 1), n + n // 10)
        claves = [2 * x for x in muestra[:n]]
        extras = [2 * x for x in muestra[n:]]
    rng = random.Random(SEED + 17)

    def elegir():
        if familia == "D3":
            limite = max(1, n // 100)
            return claves[rng.randrange(limite) if rng.random() < 0.9 else rng.randrange(limite, n)]
        return rng.choice(claves)

    hits = [elegir() for _ in range(q)]
    misses = [-(k + 1) if familia == "D1" else k + 1 for k in hits]
    # Intervalos inclusivos estrechos; pueden cruzar fronteras de 64.
    rangos = [(k, k + 31) for k in (elegir() for _ in range(nr))]
    orden = sorted(claves)
    esperados = [bisect.bisect_right(orden, hi) - bisect.bisect_left(orden, lo) for lo, hi in rangos]
    return claves, extras, hits, misses, rangos, esperados


def cargar(cur, tabla, esquema, filas):
    cur.execute(f"CREATE TEMP TABLE {tabla} ({esquema}) ON COMMIT DROP")
    buf = io.StringIO()
    for row in filas:
        buf.write("\t".join(map(str, row)) + "\n")
    buf.seek(0)
    cur.copy_from(buf, tabla)
    cur.execute("ANALYZE " + tabla)


def consultas(modo):
    if modo == "T-Tree":
        eq = "SELECT q, ttree_contains(k) FROM {w} ORDER BY q"
        rango = """SELECT q, (SELECT count(*) FROM ttree_range(lo,hi)) FROM rangos ORDER BY q"""
    elif modo == "B-tree":
        eq = "SELECT q, EXISTS (SELECT 1 FROM datos WHERE id=k OFFSET 0) FROM {w} ORDER BY q"
        rango = """SELECT q, (SELECT count(*) FROM datos WHERE id BETWEEN lo AND hi)
                   FROM rangos ORDER BY q"""
    else:
        eq = """SELECT q, id IS NOT NULL FROM {w} LEFT JOIN datos ON id=k ORDER BY q"""
        # Cada clave cae en un cubo. La expansión toca uno o dos cubos por intervalo;
        # el BETWEEN conserva exactamente los límites. No se indexa datos ni los cubos.
        rango = """SELECT r.q, count(d.id) FROM rangos r
                   CROSS JOIN LATERAL generate_series(r.lo/64,r.hi/64) b(cubo)
                   LEFT JOIN datos d ON d.id/64=b.cubo AND d.id BETWEEN r.lo AND r.hi
                   GROUP BY r.q ORDER BY r.q"""
    return [eq.format(w="aciertos"), eq.format(w="ausentes"), rango]


def leer(cur, sql):
    cur.execute(sql)
    return [v for _, v in cur.fetchall()]


def corrida(conn, ruta, datos, familia, n, rep, modo, planes):
    claves, extras, hits, misses, rangos, esperados = datos
    with conn.cursor() as c:
        c.execute("BEGIN")
        cargar(c, "datos", "id integer NOT NULL", ((x,) for x in claves))
        for nombre, valores in [("aciertos", hits), ("ausentes", misses), ("extra", extras)]:
            cargar(c, nombre, "q integer, k integer", enumerate(valores))
        cargar(c, "rangos", "q integer, lo integer, hi integer", ((i, *r) for i, r in enumerate(rangos)))
        base = dict(familia=familia, n=n, rep=rep, modo=modo)
        build = tam = 0
        if modo == "B-tree":
            _, build = medir(c.execute, "CREATE INDEX idx_datos ON datos USING btree(id)")
            tam = escalar(c, "SELECT pg_relation_size('idx_datos')")
        elif modo == "T-Tree":
            count, build = medir(escalar, c, "SELECT ttree_build('datos','id')")
            if count != n:
                raise ValueError("Construcción incompleta")
            tam = int(escalar(c, "SELECT ttree_stats()").split("bytes_core=")[1])
        fila(
            ruta / "indices.csv",
            dict(**base, operacion="construccion", cantidad=n, ms=build, bytes_indice=tam),
        )
        for op, sql, esperado in zip(
            ("W1", "W2", "W4"), consultas(modo), ([True] * len(hits), [False] * len(misses), esperados)
        ):
            if rep == 1:
                c.execute("EXPLAIN (FORMAT JSON) " + sql)
                planes[f"{familia}/{n}/{modo}/{op}"] = c.fetchone()[0][0]["Plan"]
            actual, ms = medir(leer, c, sql)
            if actual != esperado:
                raise ValueError(f"{familia} {modo} {op}: resultados distintos del oráculo")
            fila(
                ruta / "indices.csv",
                dict(**base, operacion=op, cantidad=len(actual), ms=ms, bytes_indice=tam),
            )
        # Contraste adicional: consultas aisladas por igualdad con el mismo SQL de existencia.
        puntual = (
            "SELECT ttree_contains(%s)"
            if modo == "T-Tree"
            else "SELECT EXISTS(SELECT FROM datos WHERE id=%s)"
        )

        def sondeo():
            return [escalar(c, puntual, (x,)) for x in hits[:12]]

        valores, ms = medir(sondeo)
        if not all(valores):
            raise ValueError("Fallo puntual")
        fila(
            ruta / "indices.csv",
            dict(**base, operacion="puntual", cantidad=len(valores), ms=ms, bytes_indice=tam),
        )
        insert = "INSERT INTO datos SELECT k FROM extra ORDER BY q RETURNING id"
        accion = "count(*) FILTER (WHERE ttree_insert(id))" if modo == "T-Tree" else "count(*)"
        count, ms = medir(escalar, c, f"WITH ins AS ({insert}) SELECT {accion} FROM ins")
        if count != len(extras) or escalar(c, "SELECT count(*) FROM datos") != n + count:
            raise ValueError("Inserciones incompletas")
        if modo == "T-Tree":
            if not escalar(
                c, "SELECT ttree_validate() AND (SELECT bool_and(ttree_contains(k)) FROM extra)"
            ):
                raise ValueError("T-Tree inconsistente")
        fila(ruta / "indices.csv", dict(**base, operacion="W3", cantidad=count, ms=ms, bytes_indice=tam))
        c.execute("COMMIT")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rapido", action="store_true")
    args = p.parse_args()
    ns, q, nr, reps = (
        ([5000], 200, 30, 5) if args.rapido else ([100000, 500000, 1000000], 10000, 1000, 5)
    )
    ruta = carpeta("indices", "demo" if args.rapido else "completo")
    conn = conectar()
    planes = {}
    try:
        with conn.cursor() as c:
            c.execute("CREATE EXTENSION IF NOT EXISTS ttree")
            meta = entorno(c)
        guardar(
            ruta,
            "entorno.json",
            dict(**meta, tamanos=ns, W1=q, W2=q, W4=nr, W3="10%", repeticiones=reps),
        )
        for n in ns:
            for familia in ("D1", "D2", "D3"):
                datos = generar(n, familia, q, nr)
                for rep in range(1, reps + 1):
                    orden = ["sin índice", "B-tree", "T-Tree"]
                    random.Random(SEED + rep).shuffle(orden)
                    for modo in orden:
                        corrida(conn, ruta, datos, familia, n, rep, modo, planes)
                print(n, familia, flush=True)
                guardar(ruta, "planes.json", planes)
        (ruta / "COMPLETO").touch()
        print(ruta)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
