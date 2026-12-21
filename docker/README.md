# Docker

`Dockerfile` and `docker-compose.yml` run the API. It reads the database in
`data/duckdb/`, so run the daily flow at least once first.

    docker compose -f docker/docker-compose.yml up --build

Then open http://localhost:8000/docs

The daily flow does not run in Docker yet.
