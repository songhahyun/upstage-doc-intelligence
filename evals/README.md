# Evals

Planned outputs (see docs/design.md, section 5.4):

- classification accuracy per category
- extraction accuracy per field (if ground truth is available)
- threshold sweep: review rate vs. false-pass rate
- cost per correct document

## Extraction and classification scoring

Ground-truth rules and the file format: [LABELING.md](LABELING.md).

```bash
# from the repo root, with the backend venv
python scripts/draft_ground_truth.py --metadata <metadata.jsonl>   # 1. draft, then check by hand
python scripts/run_eval.py --run-id <name>                         # 2. call the APIs (paid)
python scripts/score_eval.py --pred data/eval_runs/<name>/pred     # 3. score (offline, repeatable)
#    add --baseline data/eval_runs/<earlier> to open report.md with a better/worse table against that run
```

Scoring code: `backend/src/docflow/evals/` (`scoring.py`), tested in `backend/tests/test_eval_scoring.py`; value parsing is shared with the gate (`docflow/domain/parsing.py`).

## Run log

One summary per API run: conditions, results, error cases, and the code changes they led to. Every run report and summary states the date and time (with the UTC offset) when the API was called; `report.md` gets them from `score_eval.py`, and sections added by hand carry their own date and time. Raw outputs stay in `data/eval_runs/` (gitignored).

| Run | Date | Summary |
|---|---|---|
| `first` | 2026-12-18 | [runs/2026-12-18-first.md](runs/2026-12-18-first.md): 5/5 classified; blank amounts read as `0`; balance rows; a debit/credit swap caught by the running balance |
| `second` | 2026-12-19 | [runs/2026-12-19-second.md](runs/2026-12-19-second.md): string amounts and `row_type` fix the main errors (rows 1.00/1.00, debit 1.00); new misses fall under unbuilt gate rules (format, required, grounding); a scorer bug hid 4 wrong credit cells. Re-scored with gate rules 2–5 (`second-checks`): false passes 10 → 4 |
