# Troubleshooting

## Docker Desktop connection denied

If a test or `docker compose` command reports access denied to the Docker named pipe, Docker Desktop may be stopped or the current shell may not have access to its engine. Start Docker Desktop, verify `docker info`, and then check `docker compose ps`. The integration tests require the database services to be reachable.

## Database driver missing

Activate the project virtual environment and install its pinned dependencies before running scripts:

```powershell
python -m pip install -r requirements.txt
```

Check that `python` and `python -m pip` point to the same virtual environment. The expected driver packages are psycopg, Connector/Python, and python-oracledb.

## Port already in use

If Uvicorn cannot bind to port `8000`, another process is already listening there. Start the API on another loopback port, for example `8001`, and set `VITE_API_PROXY_TARGET` to that same API URL before running Vite.

The database host ports are configurable in the ignored `.env` file. Compose binds them to `127.0.0.1` by default.

## Dataset output already exists

The generator refuses to overwrite an existing dataset. Reuse the existing output if it is valid, choose a new `--output` directory, or remove the old generated directory only after confirming it contains no needed files.

## API job fails

Inspect the returned job status and `error` field. Common local causes are unavailable containers, missing drivers, an absent generated dataset directory, or database row counts that do not match its manifest. The API accepts catalogued baseline experiments only and runs on a bounded in-process worker pool.
