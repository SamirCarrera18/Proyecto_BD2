# Etapa II · instrucciones del laboratorio

Los comandos de la portada ejecutan todo el circuito. La demo conserva cinco repeticiones, usa 5 000 claves por familia, 200 consultas por igualdad, 30 rangos y 12 000 pedidos. El perfil completo usa las cantidades de la rúbrica. Para esta entrega se ejecutó el perfil completo en tres servidores PostgreSQL 18.6 independientes del mismo host Linux. El archivo Compose está validado con v2.39.4. Queda por repetir el circuito dentro de Docker Desktop para obtener las mediciones del entorno de presentación.

## Qué hace cada archivo

| Archivo | Responsabilidad |
|---|---|
| `compose.etapa2.yaml`, `etapa2/Dockerfile` | Tres servicios y volúmenes propios. Una imagen PostgreSQL 18.6 fijada por digest. Las cabeceras de compilación proceden del código fuente 18.6 verificado mediante SHA-256. |
| `ejecutar.py` | Automatiza Compose desde el equipo anfitrión. Guarda cada ejecución aparte y vuelve a levantar C incluso si la medición de caída falla. |
| `indices.py` | Genera D1–D3 y W1–W4, construye cada estructura, compara cada respuesta con un oráculo Python y conserva los planes de la primera repetición. |
| `fragmentos.sql` | Define cinco relaciones con claves primarias y foráneas. Inicializa los tres catálogos. |
| `distribucion.py` | Crea fragmentos, verifica reconstrucción y réplicas, genera la traza, enruta a instancias independientes y comprueba cada respuesta. |
| `resumir.py` | Valida repeticiones, correspondencia entre trazas y mezcla de operaciones. Calcula medianas a partir de los CSV crudos. |

## Resultados y unidades

El directorio `resultados/` contiene la evidencia adjunta. `ejecuciones/` recibe las nuevas corridas de Docker. Cada corrida tiene dos subcarpetas, una para índices y otra para distribución, y varios CSV de resumen en su raíz.

- **indices.csv** conserva un registro por familia, tamaño, repetición, método y operación. `ms` es la duración del lote. `bytes_indice` corresponde al tamaño inicial. W3 cuenta también la escritura de las claves en la tabla.
- **planes.json** conserva EXPLAIN por familia, tamaño, acceso y consulta. El T-Tree se invoca mediante funciones C que aparecen en las expresiones del plan o mediante Function Scan.
- **entorno.json / entorno_A,B,C.json** registran versión, sistema operativo, parámetros y tipo de despliegue. El orden de los métodos cambia según la repetición.
- **normal.csv, caliente.csv, caida.csv** contienen las 100 operaciones de cada traza, para dos estrategias y cinco repeticiones. `ms_sql` es tiempo de cliente medido. `rtt_ms` añade la ida y vuelta supuesta por acceso remoto. `ms_modelo` es su suma. Para operaciones rechazadas por indisponibilidad se registra el estado y cero trabajo. Para evaluar caída usa la proporción completada.
- **bytes_logicos** cuenta en accesos remotos la longitud UTF-8 de dos arreglos JSON compactos, uno con tipo y parámetros y otro con la respuesta. Representa carga útil del modelo. El protocolo PostgreSQL, TCP, los commits y el tráfico de preparación tienen costos diferentes.
- **inventario.json** registra cardinalidad, suma de identificadores y firmas de los catálogos por estrategia y nodo. **indice_local.csv** registra construcción y sondeos de pertenencia por fragmento. **RECUPERADO** se escribe después de volver a comprobar los conteos y las marcas de escritura.

Para recalcular los resúmenes de los datos adjuntos desde la raíz, basta usar `py -3 etapa2/resumir.py resultados`. El código abre los CSV en UTF-8.

## Cómo mostrarlo en clase

1. Ejecuta el perfil rápido o el completo. Usa `docker compose -f compose.etapa2.yaml ps` para mostrar que los tres servicios están activos.
2. Abre `ejecuciones/<corrida>/distribucion/inventario.json`. Suma los tres fragmentos y compara las firmas de los catálogos replicados.
3. En PowerShell, los comandos siguientes entran a una sesión de SQL del nodo A y listan los esquemas de cada ensayo.

```powershell
docker compose -f compose.etapa2.yaml exec nodo-a psql -U proyecto -d proyecto
```

```sql
SELECT schema_name FROM information_schema.schemata
WHERE schema_name LIKE 'bd2_%' ORDER BY schema_name;
```

Usa el identificador de `distribucion/ensayo.json` para elegir el esquema que termina en `_region`. En psql escribe los pasos siguientes sustituyendo el nombre de ejemplo por el tuyo.

```sql
SET search_path TO bd2_IDDELENSAYO_region, public;
SELECT count(*) FROM pedido;
BEGIN;
SELECT ttree_build('pedido','id');
SELECT ttree_contains(1), ttree_contains(2);
SELECT * FROM ttree_range(1,10);
SELECT ttree_validate();
COMMIT;
```

En A, por región, el rango devuelve 1, 4, 7 y 10. Tras el COMMIT se libera el árbol. Para mostrar la diferencia entre una lectura local y una global, abre `normal.csv`, filtra por `rep=1`, `estrategia=region` y compara `destinos`, `remotos`, `ms_sql` y `rtt_ms` de las operaciones `puntual` y `global`.

La simulación de distancia usa un coordinador en Python que abre una conexión real a cada nodo. El origen A, B o C se toma de la traza. Los tres servicios se consultan en serie cuando una suma requiere tres fragmentos. En la fase de caída el programa comprueba que A y B respondan y que C rechace la conexión. Solo entonces procesa la traza. Las lecturas globales exigen todas sus respuestas.

Para detener los servicios de la etapa II y conservar datos y resultados:

```powershell
docker compose -f compose.etapa2.yaml stop
```

Cada corrida nueva crea esquemas propios para sus dos estrategias. Los esquemas de ensayos anteriores siguen disponibles en los volúmenes.

## Integración con el trabajo del grupo

La base es el commit `44262a0` de SamirCarrera18/Proyecto_BD2. La carpeta del proyecto entregada incluye ambas etapas. Si el grupo ya tiene un clon, puede incorporar `etapa2/`, `compose.etapa2.yaml`, `docs/Informe_Etapa_II.pdf`, `docs/INFORME_ETAPA_II.md`, `docs/costo_acumulado.png`, `resultados/` y los cambios de `README.md` y `.gitignore` en su rama de trabajo. El informe declara la asistencia de IA y distingue los componentes del parcial de las incorporaciones de la etapa II.
