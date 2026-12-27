# VDMS V12 • Python Workers + D1

Built from V12 Multiple Sessions, Notifications and the attendance fix. No Flask, local server, SQLite file, Pillow, or background thread runs on the Worker. Use this folder separately. The entry point is src/worker.py. Your laptop can be off once deployed.

## 1. Check your current database
Open Cloudflare D1 → vdms-database → Console. Run

    SELECT COUNT(*) AS total_members FROM members;

Your screenshot showed zero. If there are already members, keep them. Never import a second database over populated tables. Before changes, export a private backup outside Git if the database contains data. With Wrangler logged in, an example from this directory is

    npx wrangler d1 export DB --remote --output=../private-backup.sql

For your existing 17-table setup run just the single statement in uploads.sql. It adds upload_parts for files split into chunks. For a completely new database run schema.sql first, then uploads.sql. Check the database name and UUID in wrangler.jsonc before remote commands. No R2 account is needed. Existing V12 tables must match schema.sql.

## 2. Choose exactly one initialization path
Keep SQL containing data, passwords, password hashes, photos, and database files outside Git. Do not send them in chat.

### A. Begin with an empty roster
If members is empty and you do not need to import historical records, from this folder run in VS Code PowerShell

    py tools/VDMS_Admin_Setup.py

Choose a unique password and paste only the generated INSERT into the D1 Console. The tool inserts only when members is empty. To retain just a compatible old admin password, supply a path to an offline DB backup as the first argument. For later admin recovery run py tools/reset_admin.py and execute both output lines privately in D1. This resets the admin password and invalidates existing admin sessions.

### B. Bring existing records from the laptop
Use a separate empty D1 database if you have already added records. Update wrangler.jsonc if using a different database. Stop the old application and back up its database first. Use a consistent SQLite backup. Never copy an active database without its pending writes. Example commands after npm ci and npx wrangler login

    py tools/migrate.py "C:\VDMS-backup\attendance.db" "..\private-import.sql"
    npx wrangler d1 execute DB --local --file=schema.sql
    npx wrangler d1 execute DB --local --file=uploads.sql
    npx wrangler d1 execute DB --local --file=../private-import.sql

Use clean local state for this rehearsal. Compare the printed counts with local counts. Only after verification, apply to your empty, schema-initialized remote DB

    npx wrangler d1 execute DB --remote --file=../private-import.sql

Use a fresh output filename. Discard partial output on errors. Never reapply the data file after a partial import without checking the target. The converter reads V12 tables only, skips login tokens and any old biometric tables, archives pending email so it cannot be replayed, and splits files for D1. It preserves existing V12 password hashes. Keep the original offline. Check member, roster, punches, work and meeting counts and sample files before switching users over. Very large exports may require further splitting.

### Verify
    SELECT id,role,status FROM members WHERE id='admin';

Expect admin, admin, Active. If already present, skip creating admin. Use only an account whose password you control.

## 3. Local test
Use Python 3.12+, uv and a recent Node.js LTS with npm. Open this extracted folder in VS Code. Run

    npm ci
    npx wrangler d1 execute DB --local --file=schema.sql
    npx wrangler d1 execute DB --local --file=uploads.sql
    py tools/VDMS_Admin_Setup.py

For synthetic local testing only, use a disposable test password and save the INSERT alone to ../local-admin.sql outside Git. If you rehearsed an import, use a separate clean test directory for synthetic tests.

    npx wrangler d1 execute DB --local --file=../local-admin.sql
    uv run pywrangler dev --port 8787

Open http://127.0.0.1:8787 and sign in. In a second terminal run

    uv run --with requests python tests/smoke.py

This test writes dummy members, attendance and work to loopback only. Use disposable local data. Run the bundle check with

    uv run pywrangler deploy --dry-run

## 4. GitHub deployment
Keep the working connection test available for rollback. A clean private GitHub repository is simplest. Alternatively place the package in a new subdirectory of your existing repository and select that subdirectory as the build root. Do not overlay it onto your old app. Never commit private data. For a new empty repository, from the extracted folder

    git init
    git add .
    git status
    git commit -m "VDMS V12 Python Worker and D1"
    git branch -M main
    git remote add origin https://github.com/YOUR-USERNAME/YOUR-NEW-REPO.git
    git push -u origin main

In Cloudflare Workers & Pages, open your existing Worker, Settings → Builds, connect or change the repository and choose main. Use the folder containing wrangler.jsonc as the build root. Confirm Worker name matches the dashboard exactly. The supplied name is attendence-mangement from the deployment log. If yours is vdms-v12, change name before deploying. Keep binding DB. Use the same working uv-enabled build environment as your connection test. Build command: npm ci && uv run pywrangler deploy --dry-run
Deploy command: uv run pywrangler deploy
If uv is missing, install it in the build environment or use the GitHub Actions workflow below instead. Avoid running two deployment pipelines. Deployment replaces the test page. For staging change both Worker name and D1 UUID to separate staging resources. Preview builds should never write production data.

Optional GitHub Actions deployment: copy deploy.yml.example to .github/workflows/deploy.yml at a clean repository root. Set repository Actions secrets CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID for the intended account. Use a scoped deployment token. Trigger manually from Actions. No credentials are included.

## 5. Validate before inviting members
Use the actual HTTPS workers.dev URL from your dashboard. Confirm admin login, create a test member and assign two sessions for today in IST. In a private mobile browser sign in as that member and punch IN then OUT separately for each session. Check meeting punch, Google Meet, work file download and Reports → Excel. Test unauthenticated access to /excel returns 403. Verify data persists after redeploy. If a deployment fails roll back the Worker version and keep D1 unchanged.

Public self-registration defaults off for the hosted site. Admin can add members. To allow public signup set the Worker variable ALLOW_REGISTRATION to yes in wrangler.jsonc under vars and redeploy. Local testing enables signup. Limit exposure with Cloudflare Access for the club and rate limits for login and uploads. The original account model gives active signed-in users access to meetings. Admin-only official editing, co-lead review and profile access follow V12. Photos use browser JPEG resizing and basic server signature/size checks, without biometric verification or full server-side image decoding. Work uploads use JavaScript and 768 KiB chunks, 50 MiB total per submission. Storage and request quotas still apply. The admin directory retains the original confirmed permanent deletion feature.

Website notifications work with DB alone. For email, configure a verified Resend sender and set RESEND_API_KEY as a Worker secret. Set EMAIL_FROM and PUBLIC_ORIGIN (the full HTTPS origin without trailing slash) as Worker secrets or deployment variables. The scheduled handler runs every two minutes, up to ten pending messages per run. Review pending notifications before enabling mail. For new admin email set a valid private address in the D1 console using UPDATE members SET email='YOUR_ADDRESS' WHERE id='admin';. Delivery history shows provider acceptance or failures. No email was sent during tests.

## Test scope
Wrangler local D1 and Python workerd tested with synthetic data. Admin login, page navigation, registration, member login, restricted Excel access, two sessions, meeting scheduling and attendance, two-part attachment round trip, work submission, evaluation, inbox, CSV, XLSX package and logout passed. Cron invocation returned ok without mail credentials. A synthetic SQLite migration was replayed in SQLite with a photo and multi-part binary file. Compressed dry run 243.66 KiB. No live deployment, real data transfer, provider delivery, full 50 MiB load test or device test was performed. Workers Free has a 10 ms CPU budget. V12 PBKDF2 with 200,000 rounds, openpyxl reports and large operations may require Workers Paid. Local elapsed times do not predict billed CPU. Check Workers metrics and error 1102 before relying on attendance. Do not reduce password protection to fit a quota.

References
https://developers.cloudflare.com/workers/platform/limits/
https://developers.cloudflare.com/d1/platform/limits/
https://developers.cloudflare.com/workers/languages/python/
