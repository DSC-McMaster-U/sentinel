# infrastructure/docker/

The backend development Dockerfile lives here to keep container configuration
with the rest of the infrastructure. Build from the repository root so Docker
can read the backend source and dependency file.

```sh
docker build -f infrastructure/docker/Dockerfile -t sentinel-backend-dev .
docker run --rm -p 127.0.0.1:8000:8000 sentinel-backend-dev
```

With the container running, open <http://127.0.0.1:8000/health> and expect
`{"status":"ok"}`. Press Ctrl+C to stop the server.

The server uses port 8000 by default. To verify a custom `PORT`, run:

```sh
docker run --rm -e PORT=8080 -p 127.0.0.1:8080:8080 sentinel-backend-dev
```

Then open <http://127.0.0.1:8080/health>.

To run the backend tests inside the same image:

```sh
docker run --rm sentinel-backend-dev python -m pytest
```

The image installs the local `sentinel-mcp` Python package because backend PR
intake imports its GitHub adapter directly. It does not start an MCP server
process; the FastAPI backend still runs in a single container.

For webhook verification, export `GITHUB_WEBHOOK_SECRET` in your host shell and
pass it at runtime. The value must match the GitHub webhook configuration:

```sh
docker run --rm -p 127.0.0.1:8000:8000 -e GITHUB_WEBHOOK_SECRET sentinel-backend-dev
```

Optionally pass an exported `GITHUB_TOKEN` with `-e GITHUB_TOKEN` for authenticated
read-only intake. Secrets are runtime configuration and are not built into the image.
