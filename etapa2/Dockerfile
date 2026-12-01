FROM debian:bookworm-slim AS compilador
RUN apt-get update && apt-get install -y --no-install-recommends \
    bison build-essential ca-certificates curl flex && rm -rf /var/lib/apt/lists/*
WORKDIR /tmp/pg
RUN curl -fsSL --retry 3 https://ftp.postgresql.org/pub/source/v18.6/postgresql-18.6.tar.gz -o pg.tgz && \
    echo "983ee554ec53dbeb9b70797bef9fcf4e67e117e7e48ca1463cc80b3ff8e8ff3f  pg.tgz" | sha256sum -c - && \
    tar xzf pg.tgz --strip-components=1 && ./configure --without-icu --without-readline --without-zlib && \
    make -j2 -C src/backend generated-headers
COPY include/ /tmp/extension/include/
COPY src/ /tmp/extension/src/
RUN cc -fPIC -O2 -shared -I/tmp/pg/src/include -I/tmp/extension/include \
    /tmp/extension/src/*.c -o /tmp/ttree.so

FROM postgres:18.6-bookworm@sha256:f1ea2a1a4fb7b68d4836be1fdcb8a6466a89b072158bf9d97663600538c294c5
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-psycopg2 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/ttree
COPY --from=compilador /tmp/ttree.so /tmp/ttree.so
COPY ttree.control sql/ttree--1.0.sql /tmp/
RUN test "$(postgres -V | awk '{print $3}')" = "18.6" && \
    cp /tmp/ttree.so "$(/usr/lib/postgresql/18/bin/pg_config --pkglibdir)/ttree.so" && \
    cp /tmp/ttree.control /tmp/ttree--1.0.sql "$(/usr/lib/postgresql/18/bin/pg_config --sharedir)/extension/"
COPY etapa2/*.py etapa2/*.sql ./etapa2/
COPY tests/test_pg.sql ./tests/
