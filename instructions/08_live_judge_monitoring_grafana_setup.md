# 08 — Live Human-as-Judge Monitoring with Grafana & PostgreSQL

In this module, you wire up **Grafana** in Docker Compose, connect it to your PostgreSQL `query_logs` table, export and version your dashboard JSON so other users get the exact same view, and monitor live `simple` vs. `agent` queries and human-as-judge (`up` / `down`) ratings.

---

## 1. Docker Compose Setup (`db` + `grafana`)

Your `docker-compose.yml` runs PostgreSQL (`pgvector`) and Grafana on the same Docker network so Grafana can reach the database via the `db` service name:

```yaml
services:
  db:
    image: pgvector/pgvector:pg16
    container_name: dz_gov_pgvector
    restart: unless-stopped
    env_file:
      - .env
    environment:
      POSTGRES_USER: ${POSTGRES_USER:-raguser}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-ragpassword}
      POSTGRES_DB: ${POSTGRES_DB:-dz_gov_rag}
    ports:
      - "${POSTGRES_PORT:-5432}:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER:-raguser} -d $${POSTGRES_DB:-dz_gov_rag}"]
      interval: 5s
      timeout: 5s
      retries: 10

  grafana:
    image: grafana/grafana:latest
    container_name: dz_gov_grafana
    ports:
      - "3000:3000"
    environment:
      GF_SECURITY_ADMIN_USER: ${GRAFANA_ADMIN_USER:-admin}
      GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_ADMIN_PASSWORD:-admin}
    volumes:
      - grafana_data:/var/lib/grafana
      - ./grafana/provisioning:/etc/grafana/provisioning
      - ./grafana/dashboards:/etc/grafana/provisioning/dashboards
    depends_on:
      db:
        condition: service_healthy
    restart: unless-stopped

volumes:
  pgdata:
  grafana_data:
```

Start the containers from the project root:

```powershell
docker compose up -d
```

---

## 2. Connect Grafana to PostgreSQL

1. Open **`http://127.0.0.1:3000`** in your browser and sign in (`admin` / `admin` by default).
2. Navigate to **Connections → Data sources → Add data source → PostgreSQL**.
3. Configure the connection:
   * **Host URL**: `db:5432`
   * **Database name**: `dz_gov_rag`
   * **User**: `raguser`
   * **Password**: `ragpassword` (or your `POSTGRES_PASSWORD` from `.env`)
   * **TLS/SSL Mode**: `disable`
4. Click **Save & test** and confirm `Database Connection OK`.

---

## 3. SQL Queries for Live Judge & Latency Panels

When creating panels in Grafana (choose **PostgreSQL** and switch the query editor to **Code**), use `query_logs`:

* **Human-as-Judge Ratings by Mode:**
  ```sql
  SELECT
    mode,
    COALESCE(feedback, 'unrated') AS rating,
    COUNT(*) AS queries
  FROM query_logs
  GROUP BY mode, COALESCE(feedback, 'unrated')
  ORDER BY mode, rating;
  ```

* **Average Latency by Mode:**
  ```sql
  SELECT
    mode,
    ROUND(AVG(latency_s)::numeric, 2) AS avg_latency_s
  FROM query_logs
  WHERE status = 'ok'
  GROUP BY mode
  ORDER BY mode;
  ```

* **Live Query & Judge Feed:**
  ```sql
  SELECT
    id,
    created_at,
    mode,
    LEFT(question, 75) AS question,
    ROUND(latency_s::numeric, 2) AS latency_s,
    doc_count,
    COALESCE(feedback, '—') AS judge,
    status
  FROM query_logs
  ORDER BY id DESC
  LIMIT 25;
  ```

Set the dashboard auto-refresh interval in the top-right corner (for example, **`5s`**) so new queries and ratings appear automatically.

---

## 4. Saving & Versioning the Dashboard for Reproducibility

To make your dashboard reproducible for other students or teammates:

1. Click **Save** in the top-right corner of your dashboard in Grafana.
2. Open **Dashboard JSON** (via the `{ }` icon or export option), download or copy the JSON, and save it to:
   `grafana/dashboards/joradp-judge.json`
3. Add provisioning files so Grafana loads the datasource and dashboard automatically on startup:
   * `grafana/provisioning/datasources/postgres.yml`
   * `grafana/provisioning/dashboards/dashboards.yml`
4. Restart Grafana and commit the configuration to Git:
   ```powershell
   docker compose up -d grafana
   git add grafana/ docker-compose.yml
   git commit -m "Add Grafana dashboard and provisioning configuration"
   ```

---

## 5. End-to-End Live Test

1. Start FastAPI on port `8000` (`uv run uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload`).
2. Serve the frontend on port `5500` (`uv run python -m http.server 5500 --directory frontend`) and open `http://127.0.0.1:5500`.
3. Submit a query, click **👍 Utile** or **👎 À revoir**, and verify the new row and rating appear in Grafana (`http://127.0.0.1:3000`).