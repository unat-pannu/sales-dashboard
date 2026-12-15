# Phase 0: hello-world deploy checklist

Goal: a public frontend URL that successfully calls a public API `/health`, with a hosted MariaDB reachable from your laptop. Do this BEFORE writing real features.

Free-tier terms change. Check each pricing/limits page on the day you sign up.

## 1. Hosted MariaDB (decide within ~90 minutes)
1. Sign up at cloud.mariadb.com and create a serverless (free) MariaDB database named `sales`.
2. Note host, port, user, password, and whether TLS is required and whether a CA file is offered.
3. From your laptop, test the connection:
   `mariadb -h <host> -P <port> -u <user> -p --ssl` (or any MySQL client with TLS on).
4. Record the free-tier limits you see (storage, connections, idle behaviour). Put them in the README later.
5. If you cannot get it working in ~90 minutes, use the fallback in PLAN.md section 9 and say so in the README.

Your SQLAlchemy URL looks like:
`mysql+pymysql://<user>:<password>@<host>:<port>/sales` with `DB_SSL=true` (and `DB_SSL_CA=<path>` if a CA file is provided).

## 2. API host (free web service)
1. Push this repo to GitHub (public).
2. Create a new web service from the repo, root directory `backend`, Docker build (the Dockerfile reads `$PORT`).
3. Environment variables: `DATABASE_URL`, `DB_SSL`, `DB_SSL_CA` (if needed), `ALLOWED_ORIGIN` (your frontend URL, set after step 3), `ACCESS_KEY`.
4. Health check path: `/health`.
5. Open `https://<api-url>/health`. Expect `{"status":"ok","db":"ok"}`. `db: error` means the connection string or TLS settings are wrong.

## 3. Frontend host (free static hosting)
1. Create a project from the repo, root directory `frontend`, build `npm run build`, output `dist`.
2. Environment variable: `VITE_API_URL=https://<api-url>`.
3. Open the frontend URL. Expect: "API reachable. Database status: ok".
4. Go back to the API host and set `ALLOWED_ORIGIN` to the exact frontend URL (no trailing slash), then redeploy the API.

## 4. Keep-warm (optional)
Add a free uptime monitor that requests `/health` every ~5 minutes. Free hosts may still sleep, so keep the "waking the server" message.

## Phase 0 acceptance
- [ ] Frontend URL loads publicly
- [ ] It shows "API reachable" (so CORS works)
- [ ] `/health` reports `db: ok` against the hosted MariaDB
- [ ] You can connect to the hosted DB from your laptop
- [ ] Free-tier limits noted
