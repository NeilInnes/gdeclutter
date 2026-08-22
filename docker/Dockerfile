FROM python:3-alpine AS builder

WORKDIR /app

RUN apk add --no-cache gcc musl-dev binutils upx

COPY /export ./export/
COPY /import ./import/
COPY /src ./src/
COPY /tests ./tests/
COPY LICENSE README.md pyproject.toml gdeclutter.spec ./

RUN python3 -m pip install . pyinstaller
RUN python3 -m unittest discover tests/
RUN pyinstaller --clean gdeclutter.spec

FROM alpine:latest

ENV TERM=xterm-256color \
    COLORTERM=truecolor

COPY --from=builder /app/dist/gdeclutter /usr/local/bin/gdeclutter

ENTRYPOINT ["gdeclutter"]