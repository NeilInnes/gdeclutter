FROM python:3.11-slim-bookworm AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    patchelf \
    && rm -rf /var/lib/apt/lists/*

COPY /export ./export/
COPY /import ./import/
COPY /src ./src/
COPY /tests ./tests/
COPY LICENSE README.md pyproject.toml ./

RUN python -m pip install --no-cache-dir . "nuitka[onefile]"
RUN python -m unittest discover tests/
RUN python -m nuitka \
          --standalone \
          --onefile \
          --assume-yes-for-downloads \
          --include-package-data=tldextract \
          --include-package-data=certifi \
          --output-filename=gdeclutter \
          --nofollow-import-to=tkinter,unittest,pydoc,doctest \
          --python-flag=-m \
          src/gdeclutter

FROM debian:bookworm-slim AS runtime-base

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    ncurses-term \
    && rm -rf /var/lib/apt/lists/*

FROM runtime-base AS ci-target

ARG TARGETARCH
COPY bin/${TARGETARCH}/gdeclutter /usr/local/bin/gdeclutter

ENTRYPOINT ["gdeclutter"]

FROM runtime-base AS default

COPY --from=builder /app/gdeclutter /usr/local/bin/gdeclutter

ENTRYPOINT ["gdeclutter"]