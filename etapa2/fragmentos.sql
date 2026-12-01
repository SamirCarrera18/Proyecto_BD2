CREATE TABLE region (id integer PRIMARY KEY, nombre text NOT NULL);
CREATE TABLE producto (id integer PRIMARY KEY, centimos integer NOT NULL);
CREATE TABLE cliente (id integer PRIMARY KEY, region_id integer NOT NULL REFERENCES region);
CREATE TABLE pedido (id integer PRIMARY KEY, cliente_id integer NOT NULL REFERENCES cliente,
                     revisado boolean NOT NULL DEFAULT false);
CREATE TABLE detalle (pedido_id integer PRIMARY KEY REFERENCES pedido,
                      producto_id integer NOT NULL REFERENCES producto, cantidad integer NOT NULL);
INSERT INTO region VALUES (0,'Arequipa'), (1,'Lima'), (2,'Cusco');
INSERT INTO producto SELECT g, 100+g*7 FROM generate_series(1,128) g;
INSERT INTO cliente SELECT g,(g-1)%3 FROM generate_series(1,3000) g;
