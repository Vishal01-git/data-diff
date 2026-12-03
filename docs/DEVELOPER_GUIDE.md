# 🛠️ Data Validator — Developer & Architecture Guide

This guide explains the internal architecture, module responsibilities, extension points, and development workflow for engineers maintaining or extending **Data Validator**.

---

## 1. High-Level Architecture

The repository is organized into two cleanly separated layers:
1. **`data_diff/` (Core SQL Dialect & Tree-Diff Engine):** Low-level database drivers, SQL AST compiler, dialect-specific MD5/type primitives, and `hashdiff` / `joindiff` algorithms.
2. **`validator/` (Enterprise Reconciliation, Orchestration, Reporting & UI):**
   - `validator/config/`: Pydantic v2 YAML manifest models (`manifest.py`) and connection/env-var resolution (`connections.py`).
   - `validator/engine/`: The 3-tier validation engine (`count_validator.py`, `schema_validator.py`, `data_validator.py`, `normalizers.py`).
   - `validator/orchestrator/`: Concurrent batch runner (`runner.py`) with per-connection semaphores, exponential backoff retries, and SQLite checkpointing (`checkpoint.py`).
   - `validator/reporting/`: Self-contained HTML report (`html_report.py` + `templates/sit_report.html.j2`) and JSON/CSV/JUnit XML exporters (`exporters.py`).
   - `validator/ui/`: Streamlit Web Studio (`app.py`, `state.py`, `storage.py`, `introspect.py`, `log_stream.py`, and `views/`).
   - `validator/security.py` & `validator/observability.py`: Credential masking filters, PII sample redaction, structured JSON logging, and metrics tracking.
   - `validator/cli.py`: Unified Typer CLI (`data-validator`).

```
CLI (validator/cli.py)  ──or──  Streamlit UI (validator/ui/app.py)
                                      │
                                      ▼
                     BatchRunner (validator/orchestrator/runner.py)
                      ├── CheckpointTracker (SQLite resume state)
                      ├── ConnectionResolver (cached DB pools + semaphores)
                      └── 3-Tier Engine:
                           ├── Tier 1: CountValidator
                           ├── Tier 2: SchemaValidator (configs/type_mappings.yaml)
                           └── Tier 3: DataValidator (bucket_hash / keyless / hashdiff / joindiff)
                                      │
                                      ▼
                     Dialects (data_diff/databases/: athena, maxcompute, mssql, postgresql, duckdb)
                                      │
                                      ▼
                     Reporters (HTML Dashboard, summary.json, mismatches.csv, junit.xml)
```

---

## 2. How Tier 3 Data Validation Works

### Mode Routing (`DataValidator._determine_mode`)
- **No `primary_keys`:** Automatically routes to `keyless`.
- **`mode="bucket_hash"` (or `auto` with Athena/MaxCompute):**
  1. Groups rows into $N$ deterministic buckets (default `64`) via `MOD(ABS(md5_as_int(pk)), N)` and computes `COUNT(*)` + `SUM(md5_as_int(concat_all_cols))` per bucket (**2 queries total** for matching tables).
  2. Only fetches rows from differing buckets to pinpoint `EXCLUSIVE_SOURCE`, `EXCLUSIVE_TARGET`, and `VALUE_DIFF` samples.
- **`mode="keyless"`:**
  1. Compares `COUNT(*)`, `COUNT(DISTINCT row_hash)`, and `SUM(row_hash)` across both tables.
  2. If checksums differ, drills down via deterministic `row_hash` buckets (`MOD(ABS(row_hash), N)`) to extract exact differing sample rows without loading full tables into memory.
- **`match_scope="source_in_target"` (Subset Mode):**
  - Verifies that **100% of Source rows exist in Target with identical values**, while allowing extra rows in Target (reports `extra_target_rows_count` instead of failing).

### Type-Safe & NULL-Safe Row Hashing (`_col_to_safe_string_expr`)
To prevent SQL cast failures and silent NULL drops across engines:
- **`binary` / `varbinary` / `blob`:** Converted via `to_hex(col)` (Athena/Trino), `encode(col, 'hex')` (PostgreSQL), `hex(col)` (DuckDB/MaxCompute), or `CONVERT(VARCHAR(MAX), col, 2)` (MSSQL).
- **Complex Types (`array`, `map`, `struct`, `json`):** Converted via `json_format(cast(col as json))` on Athena/Trino.
- **Timestamps & Booleans:** Canonicalized to UTC `YYYY-MM-DD HH:MM:SS` and `'1'`/`'0'`.
- **NULL Safety:** Every column is wrapped in `COALESCE(<expr>, '<NULL>')` so nullable columns never turn `||` concatenations into `NULL` or cause `CONCAT_WS` shifts.
- **Wide Tables:** Athena/Trino uses `array_join(ARRAY[...], '|')` to avoid AST depth limits on tables with 70+ columns.

---

## 3. Adding a New Database Dialect

1. **Create Driver (`data_diff/databases/<engine>.py`):**
   - Subclass `BaseDialect` (implementing `quote`, `to_string`, `md5_as_int`, `md5_as_hex`, `normalize_timestamp`, `normalize_number`).
   - Subclass `Database` (implementing `_query`, `select_table_schema`, `close`).
2. **Register URI Scheme (`data_diff/databases/_connect.py` & `__init__.py`):**
   - Add scheme mapping in `DATABASE_BY_SCHEME`.
3. **Wire Connection & Normalizers:**
   - Add dialect branch in `validator/config/connections.py:_instantiate_database`.
   - Add type mappings in `configs/type_mappings.yaml` and SQL normalizers in `validator/engine/normalizers.py`.
   - Add unit tests in `tests/unit/test_<engine>_dialect.py`.

---

## 4. Per-User UI Isolation & Local Storage

- `data-validator ui` binds strictly to `127.0.0.1` by default.
- Saved connections, batch presets, and per-session report outputs live in `Path.home() / ".data-validator"` (overrideable via `DATA_VALIDATOR_HOME`), ensuring teammates sharing the repository never overwrite each other's credentials or state.

---

## 5. Development, Testing & Linting

```powershell
# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Install editable with dev tools
pip install --no-build-isolation -e ".[dev,ui]"

# Run linter (must pass with 0 errors)
ruff check .

# Run full test suite with coverage
pytest tests -v --cov=validator --cov-report=term-missing
```
