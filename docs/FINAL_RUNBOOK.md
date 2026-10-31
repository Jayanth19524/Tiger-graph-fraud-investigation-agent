# Final round runbook (run on the Mac, in order)

Stop at the first step that fails and paste its output. Never paste `.env`.

## 0. Setup
```bash
cd ~/Documents/GitHub/Tiger-graph-dev
uv sync --extra dev
uv run python -m ops.gemini_check          # lists the Gemini models your key can use
```
Put the model it recommends in `.env` as `GEMINI_MODEL=...` (default gemini-2.5-pro).

## 1. Rebuild data (final-round counts: tx 650,938 / idn 160,325 / closed cases 5,585 / case pack 18)
```bash
make db features cms facts ids
make test test-data
```
Expected: `make db` prints no FAIL; `make test` passes (a few Round 1 count tests were loosened, report any failure).

## 2. Backtest on Round 1 (leak free) and check the simulator guard
```bash
uv run python qa/make_r1_eval_db.py
ENGINE_FACTS_DB=data/r1eval.duckdb uv run python -m engine.run_cases --out runs/r1-off --sheet runs/r1-off/sheet.md
python qa/score_truth.py --answers runs/r1-off
```
Then set `simulator.deny_requires_no_legit: true` in `policy/fraud_policy.yaml` and repeat with `--out runs/r1-on`.
Keep `true` only if "legitimate harmed" drops and "frauds unblocked" stays 0/10. Baseline (old submission): 2/10 legitimate harmed, 0/10 frauds unblocked.

## 3. Graph (skip if Savanna already holds January)
```bash
make awake
make rebuild FROM=schema        # or: make load algos install-queries describe
```

## 4. Final 18 cases with Gemini
```bash
make awake
uv run python -m agent.bench --run-id final1 --cases all --llm-backend gemini
make validate
```
Official grader (structure and policy findings):
```bash
mkdir -p /tmp/teams/us && rm -rf /tmp/teams/us/cases && cp -r runs/final1/answers /tmp/teams/us/cases 2>/dev/null || (mkdir -p /tmp/teams/us/cases && cp runs/final1/*/answer.json /tmp/teams/us/cases/)
python dataset/grader/grade.py --teams-dir /tmp/teams --case-pack data/raw/case_pack.csv --transactions data/raw/transactions.csv --out /tmp/report.json
```
Zero hard and zero policy findings is the bar. A block or FILE_REPORT on a legitimate case scores zero, so read every blocked case by hand.

## 5. Submit
```bash
make promote RUN_ID=final1
git add -A && git commit -m "final submission" && git rev-parse HEAD
```
Confirm `git log --all -- .env` prints nothing before pushing. `dataset/` is untracked; leave it out.
