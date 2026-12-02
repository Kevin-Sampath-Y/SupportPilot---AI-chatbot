# Run SupportPilot v2 on Windows (VS Code + PowerShell)

## 0. Prerequisites
Python 3.11+ (tick "Add python.exe to PATH"), VS Code, Git. Check: `python --version`.

## 1. Open the project
Unzip `supportpilot_v2.zip` → in VS Code: **File → Open Folder…** → the `supportpilot_v2` folder → **Terminal → New Terminal** (PowerShell).

## 2. Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install --upgrade pip
pip install -r requirements-dev.txt
pip install -e .
Copy-Item .env.example .env
```
VS Code: **Ctrl+Shift+P → Python: Select Interpreter →** `.venv`.

## 3. Verify everything (no API key needed)
```powershell
python scripts/run_all.py
```
Expect the final line `ALL STEPS PASSED` (266 tests, 15/15 spec scenarios, 15/15 complex scenarios).

## 4. Start the app (one command, venv active)
```powershell
python scripts/run_demo.py --open
```
This starts the API (8000) and **two separate web apps**: the customer chat at http://localhost:8501 and the agent workspace at http://localhost:8502 (`--open` opens both). Ctrl+C stops everything. API docs: http://127.0.0.1:8000/docs.

Prefer separate terminals? Run these in three (venv active in each):
```powershell
uvicorn supportpilot.api.main:app --port 8000
streamlit run src/supportpilot/ui/customer_app.py --server.port 8501
streamlit run src/supportpilot/ui/agent_app.py --server.port 8502
```
Place the two browser windows side by side to see the live conversation.

## 5. Tour (3 minutes)
1. Click **Multi-order check**. 2. (Customer app) sign-in page → email `asha.rao@example.com` → **Send one-time code** → the demo inbox shows the code → **Verify** (or **Continue as guest**).
3. Ask *"show my orders"*, then *"cancel my order"* (Pip asks which), then *"return QC-10010 because it's too tight"* → **Confirm**.
4. (Agent app, http://localhost:8502) sign in as `priya` / `QuickCart!2026` → **Approvals** → **Approve** the return → customer's **My orders** shows it. 5. In the customer chat type *"I want a human"* → agent app **Inbox** → pick the case → **Take over** → reply → it appears in the customer chat; answer as the customer and the reply appears in the inbox within a few seconds. 6. Sign in as `dana` (supervisor) to see the **Team** page.

## 6. Turn on Gemini (optional)
Get a free key at https://aistudio.google.com/apikey → in `.env` set `GEMINI_API_KEY=your-key` → restart both servers. The sidebar badge changes to **Gemini**.
Then run the live evaluation: `python scripts/run_eval_v2.py --mode live`. (Free-tier model availability changes; edit `GEMINI_MODEL` if a name is rejected.)

## 7. Turn on Neon (optional)
See `docs/NEON_SETUP.md` (5 minutes). Then `python scripts/verify_database.py`.

## 8. Publish on GitHub
```powershell
git init ; git add . ; git commit -m "SupportPilot v2"
git branch -M main ; git remote add origin https://github.com/<you>/supportpilot.git ; git push -u origin main
```
`.env`, `data/` and `.venv/` are in `.gitignore`. Add 3 screenshots from `docs/evidence/` to your LinkedIn post and link the repo.

## Troubleshooting
* *"Can't reach the SupportPilot API"* - start uvicorn first (port 8000).  * Port busy - add `--server.port 8502` / `--port 8001` (and update `SUPPORT_API_BASE_URL`).
* Gemini quota/model errors - the app falls back automatically; the chat trace shows `engine: gemini->demo`.
