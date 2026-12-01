# Evaluación del T-Tree y distribución de pedidos

**Bases de Datos II · Universidad Católica San Pablo · 2026-II**  
**Informe de la etapa II** | Proyecto de indexación y distribución en PostgreSQL

## ¿Cuándo se recupera el costo de construir el árbol?

En un millón de claves enteras aleatorias, construir el T-Tree tomó **413,57 ms**. Una vez construido, respondió 10 000 búsquedas exitosas en **4,34 ms**. El B-tree necesitó **245,37 ms** para construirse y **38,77 ms** para el mismo lote. Cuando ambos empiezan desde cero, la ventaja en consultas del T-Tree compensa su construcción alrededor del **quinto lote** de esta carga. Para aprovecharla, los lotes deben caber en la misma transacción.

![Costo acumulado estimado a partir de las medianas de construcción y W1.](costo_acumulado.png)

La ubicación de los datos también cambió el resultado. Para una carga de 70 lecturas y 30 escrituras, distribuir los pedidos por región requirió **10 viajes remotos** por lote normal. Distribuirlos por hash requirió **96**. Ambas alternativas conservaron un millón de pedidos y produjeron las mismas respuestas con los tres nodos disponibles.

## Estructura e integración heredadas

El T-Tree del parcial almacena hasta 16 enteros ordenados por nodo y conserva el balance de alturas mediante rotaciones. Para buscar una clave, compara primero con los extremos del nodo. Si está dentro de sus límites, hace búsqueda binaria. Para buscar un rango inclusivo, recorre únicamente las ramas que pueden intersectarlo. La inserción desplaza claves, puede trasladar el mínimo al subárbol izquierdo y rebalancea al regresar. Con capacidad de nodo fija, la altura logarítmica acota el recorrido de una búsqueda puntual. Un rango también paga por las claves que devuelve.

El B-tree de PostgreSQL organiza entradas en páginas y permanece disponible entre sesiones. El planificador puede elegirlo para igualdad y rangos. El T-Tree del grupo ofrece funciones SQL explícitas. Dentro de una transacción, **ttree_build** lee la columna mediante SPI y llama al núcleo C. **ttree_contains**, **ttree_range** y **ttree_insert** operan sobre el árbol de ese proceso. COMMIT o ROLLBACK libera la estructura. Para agregar una fila hay que actualizar también la tabla.

**Alcance de la comparación.** Ambos caminos responden preguntas sobre claves. El B-tree además permite localizar filas persistentes y mantener restricciones. El experimento distribuido conserva sus claves primarias B-tree y usa el T-Tree para evaluar pertenencia local.

<div class="salto"></div>

# Método experimental

Se evaluaron tres tamaños, **100 000, 500 000 y 1 000 000**, con tres caminos de acceso y cinco repeticiones por combinación. Cada repetición reconstruyó la tabla temporal y la estructura. El orden de los métodos se permutó de forma reproducible. Se reporta la **mediana** para que una repetición excepcional tenga menos influencia.

| Familia | Datos y distribución de acceso |
|---|---|
| D1 · secuencial | Enteros 1 a N en orden. Las nuevas claves continúan la secuencia. Las consultas ausentes usan valores negativos. |
| D2 · aleatoria | Muestreo uniforme sin reemplazo de N + N/10 enteros en 1 a 2N. Se duplican para obtener claves pares. Las primeras N forman la tabla y las restantes se reservan para inserción. Sumar uno a un acierto produce una clave ausente. |
| D3 · sesgada | Mismas claves y mismo orden físico que D2. Cada selección tiene probabilidad 0,90 de caer en el primer 1 % de las filas. El resto se elige en el otro 99 %. |

La semilla base es **20260911**. El generador de datos usa la semilla base + N y el generador de consultas usa la base + 17. Cada método recibe las mismas claves, las mismas operaciones y el mismo orden lógico. El T-Tree acepta INTEGER y rangos. Las cargas de cadenas y prefijos corresponden a otras estructuras de la rúbrica.

| Operación por repetición | Trabajo medido |
|---|---|
| Construcción | CREATE INDEX para B-tree y lectura SPI más inserción de las N claves para T-Tree. El camino sin índice tiene costo de construcción de índice igual a cero. |
| W1 / W2 | 10 000 búsquedas exitosas y 10 000 ausentes. Se compara el booleano de **cada solicitud** con el esperado. |
| W3 | Inserción del 10 % de N en el mismo orden. Los tres métodos escriben en la tabla. El camino T-Tree también actualiza y valida el árbol. |
| W4 | 1 000 rangos inclusivos de la forma [k, k + 31]. El recuento de cada rango se verifica con búsqueda binaria sobre una lista ordenada independiente. |
| Sonda puntual | 12 peticiones individuales por conexión, tomadas de W1. Permiten observar la diferencia entre consultar por separado y resolver un lote. |

**Interpretación de los tiempos.** W1, W2 y W4 son lotes de consultas lógicas. Sin índice, PostgreSQL puede recorrer la tabla una vez y cruzarla con la lista de solicitudes. Para W4 se agrupan candidatos en bloques de 64 valores y se aplican los límites exactos. B-tree usa sondeos indexados. T-Tree invoca las funciones C por solicitud. La sonda puntual usa una llamada SQL por clave en los tres casos. Los planes de ejecución y el detalle de todas las repeticiones acompañan al informe.

<div class="salto"></div>

# Resultados del índice

**Claves aleatorias D2 · mediana en milisegundos por lote.** W1 y W2 contienen 10 000 búsquedas, W4 contiene 1 000 rangos y W3 inserta el 10 % de cada tamaño. La última columna muestra el tamaño inicial del índice en MiB.

| Claves | Acceso | Construir | W1 | W2 | W4 | W3 | MiB |
|---:|---|---:|---:|---:|---:|---:|---:|
| 100 000 | Sin índice | 0 | 7,40 | 6,90 | 16,68 | 2,76 | 0 |
| 100 000 | B-tree | 18,27 | 9,68 | 7,08 | 3,55 | 9,92 | 2,16 |
| 100 000 | T-Tree | 28,21 | 3,20 | 2,99 | 1,26 | 6,43 | 0,80 |
| 500 000 | Sin índice | 0 | 31,09 | 24,08 | 154,21 | 13,86 | 0 |
| 500 000 | B-tree | 117,46 | 33,07 | 13,34 | 12,96 | 92,11 | 10,73 |
| 500 000 | T-Tree | 180,55 | 4,47 | 4,19 | 1,43 | 40,72 | 3,96 |
| 1 000 000 | Sin índice | 0 | 54,94 | 43,73 | 258,20 | 29,05 | 0 |
| 1 000 000 | B-tree | 245,37 | 38,77 | 19,48 | 16,17 | 297,00 | 21,45 |
| 1 000 000 | T-Tree | 413,57 | 4,34 | 3,89 | 1,46 | 98,46 | 7,95 |

**El costo inicial cambia la elección.** En D2 con un millón de claves, construir y resolver un solo W1 costó aproximadamente 417,91 ms con T-Tree y 284,14 ms con B-tree. La estimación del quinto lote proviene de dividir la diferencia de construcción (168,20 ms) entre el ahorro por lote (34,43 ms). Es una estimación a partir de medianas. Si el B-tree ya existe, el punto de equilibrio se desplaza.

**Las inserciones favorecieron la tabla sin índice.** Con un millón de filas, las 100 000 inserciones tardaron 29,05 ms sin índice, 98,46 ms con T-Tree y 297,00 ms con B-tree. En esta prueba se usaron tablas temporales. Las cifras describen inserción y mantenimiento local durante la transacción.

**El orden y el sesgo influyeron de forma distinta.** Para un millón de filas, construir el T-Tree en orden secuencial (D1) tomó 201,07 ms, frente a 413,57 ms en D2. Con acceso sesgado (D3), el B-tree resolvió W1 en 26,12 ms frente a 38,77 ms en D2. La sonda sin índice cayó de 191,95 a 18,13 ms por 12 consultas. Las claves calientes están cerca del inicio físico y una consulta individual de existencia puede detenerse al encontrarlas. El T-Tree obtuvo 5,25 ms en W1 de D3, frente a 4,34 ms en D2.

**Tamaño.** Para B-tree se midieron los bytes de la relación de índice con pg_relation_size. Para T-Tree se sumaron la cabecera y los nodos C. El segundo valor excluye la sobrecarga del asignador, la tabla SPI de construcción y la memoria del proceso. Los CSV permiten consultar las 162 medianas de las tres familias.

<div class="salto"></div>

# Diseño distribuido

Se modeló una aplicación de ventas en **Arequipa (A), Lima (B) y Cusco (C)**. El esquema contiene cinco relaciones enlazadas. Cada pedido pertenece a un cliente y cada línea de detalle referencia un pedido y un producto. El cliente referencia su región. Para este ensayo se generó una línea por pedido.

| Relación | Distribución | Razón |
|---|---|---|
| Región, producto y cliente | Copia íntegra de 3 regiones, 128 productos y 3 000 clientes en A, B y C. | Son catálogos estáticos durante la prueba. Cada nodo puede validar sus claves foráneas y resolver uniones y precios localmente. |
| Pedido | Un millón de filas con un único propietario por estrategia. | Cada escritura se confirma en un solo servidor. Se evita sincronizar copias de hechos que cambian. |
| Detalle | Fragmentación derivada. Cada línea reside junto a su pedido. | Los nodos pueden calcular importes localmente y devolver solo un recuento y una suma al coordinador. |

| Asignación | Nodo A | Nodo B | Nodo C |
|---|---:|---:|---:|
| Por región del cliente | 333 334 | 333 333 | 333 333 |
| Por hash del identificador del pedido | 333 331 | 333 338 | 333 331 |

En la asignación regional, el generador da al pedido k el cliente 1 + ((k − 1) módulo 3 000). La región de ese cliente es (k − 1) módulo 3. En la alternativa hash, el dueño es **((k × 2 654 435 761) módulo 2³²) módulo 3**. Los restos 0, 1 y 2 corresponden a A, B y C. La verificación comprobó dueño, número de pedidos y detalles, suma de identificadores y coincidencia de firmas de los catálogos.

## Operaciones y tráfico

Cada traza contiene 35 lecturas puntuales de pedido e importe, 20 resúmenes regionales, 5 resúmenes globales, 10 consultas de precio y 30 actualizaciones de pedidos. El resumen agrega hasta 3 000 identificadores consecutivos. En la carga normal, 34 solicitudes parten de A, 33 de B y 33 de C. En la carga concentrada, la mezcla es 80/10/10. El punto de venta pide órdenes de su región. Una consulta global debe sumar los tres fragmentos en ambas estrategias.

El coordinador usa conexiones reales a los tres servidores. Se contabiliza un viaje de ida y vuelta por destino remoto, con **20 ms entre A y B, 40 ms entre A y C y 25 ms entre B y C**. Las consultas a fragmentos se ejecutan en serie. El tiempo modelado suma el tiempo SQL medido por el cliente y los RTT de la ruta. El volumen de transferencia representa los parámetros y las respuestas lógicas codificadas en JSON compacto.

<div class="salto"></div>

# Resultados de distribución

**Medianas de cinco lotes de 100 operaciones.** El tiempo SQL mide las solicitudes realizadas. El tiempo con RTT añade la distancia simulada. En la caída, los tiempos solo acumulan operaciones resueltas y la disponibilidad se evalúa por la columna de completadas.

| Carga | Asignación | Completadas | Viajes remotos | Bytes lógicos | SQL (ms) | Con RTT (ms) |
|---|---|---:|---:|---:|---:|---:|
| Normal | Región | 100 | 10 | 500 | 163,78 | 468,78 |
| Normal | Hash | 100 | 96 | 4 462 | 190,32 | 2 920,32 |
| 80 % desde A | Región | 100 | 10 | 500 | 190,14 | 487,70 |
| 80 % desde A | Hash | 100 | 92 | 4 292 | 194,49 | 2 972,88 |
| C apagado | Región | 64 | 0 | 0 | 27,41 | 27,41 |
| C apagado | Hash | 34 | 14 | 575 | 5,58 | 285,58 |

**Qué explica los viajes.** En la carga normal, por región, las 20 consultas regionales se resolvieron en el nodo de origen. Por hash, cada consulta regional necesitó tres fragmentos y generó dos viajes remotos, 40 en total. Las cinco consultas globales generaron diez viajes en ambas estrategias. La agregación local permitió que cada fragmento devolviera dos números aun cuando leyó muchas filas.

**Concentración en A.** La asignación regional recibió una mediana de 81 llamadas SQL en A en la carga 80/10/10. El hash recibió 60. Las cinco consultas globales también generan llamadas en otros nodos. El hash distribuyó mejor las llamadas, a costa de mayor comunicación. Esta traza secuencial permite observar la concentración y los viajes. Medir saturación o colas requeriría clientes concurrentes.

**Caída y recuperación.** Se apagó el servidor C y se comprobó que A y B siguieran aceptando conexiones. Se repitió la traza normal con las mismas semillas. Una solicitud nacida en C quedó fuera de servicio. Desde A o B, solo se aceptó una operación si todos sus fragmentos estaban disponibles. Las consultas regionales de A y B pudieron continuar con fragmentación regional. En hash, cualquier consulta regional requería C. Las globales quedaron indisponibles en ambas estrategias. Al reiniciar C se verificaron los seis conteos de fragmentos y las marcas de escritura.

**Qué índice usar en cada nodo.** En el fragmento regional de A, 1 000 sondeos de pertenencia tomaron 3,52 ms con el B-tree ya disponible y 1,44 ms con el T-Tree ya construido. Construir el T-Tree local costó 66,76 ms. Para obtener pedidos completos, unir relaciones y confirmar escrituras conviene mantener las claves primarias B-tree. El T-Tree tiene sentido para muchas verificaciones de claves dentro de una misma transacción de lectura.

<div class="salto"></div>

# Conclusiones y reproducibilidad

1. **Consultas repetidas dentro de una transacción.** El T-Tree redujo el tiempo de igualdad y rango en D2 una vez construido. La duración de la transacción y el número de lotes determinan si ese ahorro compensa el costo inicial.
2. **Consultas ocasionales y escrituras.** Para D2 con un millón de claves, el B-tree se construyó más rápido y el acceso sin índice insertó más rápido. El índice persistente además resuelve acceso a filas y restricciones en la aplicación distribuida.
3. **Ubicación de los datos.** Para ventas consultadas desde su región, conviene colocar pedido y detalle en su región y replicar los catálogos estáticos. El hash repartió mejor las llamadas con un origen dominante, pero encareció las agregaciones regionales y redujo la disponibilidad durante la caída de C.

## Condiciones y límites

Se ejecutaron PostgreSQL **18.6**, Python 3.12.14 y Linux x86-64 en un mismo host, con tres instancias independientes y conexiones TCP locales. Los servidores usaron 128 MiB de shared_buffers, 64 MiB de work_mem por sesión, JIT desactivado y cero trabajadores paralelos por consulta. Los resultados adjuntos corresponden a esta ejecución nativa. La entrega incluye el entorno Docker de tres contenedores para repetir las mediciones del curso. Se validó la configuración Compose. La ejecución íntegra en Docker Desktop queda pendiente.

La tabla del benchmark es temporal y contiene una sola columna. Los datos se cargan antes de medir y la caché queda bajo el control del sistema. Los tiempos incluyen la llamada del cliente y, donde corresponde, la recepción de resultados. W3 excluye el COMMIT. El bloqueo de construcción y la duración transaccional del T-Tree limitan su uso con escritores concurrentes. Los experimentos distribuidos tienen un coordinador secuencial, catálogos de solo lectura, una línea por pedido y agregación por fragmento. El modelo de red excluye variación del RTT, ancho de banda, reintentos, detección de fallos y conmutación automática. La aplicación rechaza resultados parciales.

## Cómo repetir y auditar

Desde la raíz del proyecto, con Docker Desktop y Python 3 en Windows, ejecutar **py -3 etapa2/ejecutar.py**. Para una demostración breve agregar **--rapido**. Los CSV adjuntos están en **resultados/** y las siguientes ejecuciones se escriben en **ejecuciones/**. Para verificar la matriz y recalcular medianas utilizar **py -3 etapa2/resumir.py resultados**. El README incluye una consulta de defensa que demuestra el rango del T-Tree sobre el fragmento A.

**Procedencia.** La extensión C, sus pruebas y el benchmark preliminar provienen de la etapa I del equipo, commit 44262a0. La etapa II incorpora los generadores, workloads, verificación, distribución, análisis y documentación con asistencia de OpenAI Codex. PostgreSQL, Docker y Psycopg se reutilizaron como herramientas externas.

**Referencias**

- Lehman, T. y Carey, M. (1986). [A Study of Index Structures for Main Memory Database Management Systems](https://www.vldb.org/conf/1986/P294.PDF), VLDB.
- PostgreSQL 18. [Tipos de índices](https://www.postgresql.org/docs/18/indexes-types.html) y [Server Programming Interface](https://www.postgresql.org/docs/18/spi.html).
- [Repositorio base del equipo](https://github.com/SamirCarrera18/Proyecto_BD2). Rúbrica de proyecto CS272, 2026-II, secciones 6 a 9.
