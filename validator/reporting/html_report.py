"""HTML Report generator using self-contained Jinja2 template with executive analytics."""

from pathlib import Path
from typing import Any, Dict, Union

from jinja2 import Environment, FileSystemLoader

from validator.orchestrator.runner import BatchValidationResult

TEMPLATES_DIR = Path(__file__).parent / "templates"


def format_bytes_human(num_bytes: int) -> str:
    """Format byte count into human-readable KB / MB / GB / TB string."""
    if not num_bytes or num_bytes <= 0:
        return "0 B"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:,.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


def format_duration_human(seconds: float) -> str:
    """Format elapsed seconds into human-readable duration (e.g. 45m 48s or 2.15s)."""
    if seconds < 60:
        return f"{seconds:.2f}s"
    mins, secs = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins}m {secs}s"
    return f"{mins}m {secs}s"


def compute_report_analytics(result: BatchValidationResult) -> Dict[str, Any]:
    """Compute executive percentages, tier health metrics, and SVG donut chart geometry."""
    total = max(result.total_tables, 1)
    passed = result.passed_tables
    error_cnt = sum(1 for t in result.table_results if t.status == "ERROR")
    failed_only = sum(1 for t in result.table_results if not t.passed and t.status != "ERROR")
    skipped = result.skipped_tables

    pass_rate_pct = round((passed / total) * 100.0, 1) if result.total_tables > 0 else 0.0
    fail_rate_pct = round((failed_only / total) * 100.0, 1) if result.total_tables > 0 else 0.0
    error_rate_pct = round((error_cnt / total) * 100.0, 1) if result.total_tables > 0 else 0.0
    skip_rate_pct = round((skipped / total) * 100.0, 1) if result.total_tables > 0 else 0.0

    # Tier-level health breakdown
    t1_tot = sum(1 for t in result.table_results if t.count_result is not None)
    t1_pass = sum(1 for t in result.table_results if t.count_result is not None and t.count_result.passed)
    t2_tot = sum(1 for t in result.table_results if t.schema_result is not None)
    t2_pass = sum(1 for t in result.table_results if t.schema_result is not None and t.schema_result.passed)
    t3_tot = sum(1 for t in result.table_results if t.data_result is not None)
    t3_pass = sum(1 for t in result.table_results if t.data_result is not None and t.data_result.passed)

    # SVG Donut geometry (r=50, circumference = 2 * pi * 50 = 314.159)
    circ = 314.16
    pass_len = round((passed / total) * circ, 2) if result.total_tables > 0 else 0.0
    fail_len = round((failed_only / total) * circ, 2) if result.total_tables > 0 else 0.0
    err_len = round((error_cnt / total) * circ, 2) if result.total_tables > 0 else 0.0
    skip_len = round((skipped / total) * circ, 2) if result.total_tables > 0 else 0.0

    # Top slowest tables (up to 6) for horizontal bar chart
    sorted_by_dur = sorted(result.table_results, key=lambda t: t.execution_time_seconds, reverse=True)[:6]
    max_dur = max((t.execution_time_seconds for t in sorted_by_dur), default=1.0) or 1.0
    top_duration_bars = [
        {
            "name": t.table_name,
            "duration": t.execution_time_seconds,
            "duration_human": format_duration_human(t.execution_time_seconds),
            "pct": max(4, round((t.execution_time_seconds / max_dur) * 100.0, 1)),
            "status": t.status,
        }
        for t in sorted_by_dur
    ]

    return {
        "pass_rate_pct": pass_rate_pct,
        "fail_rate_pct": fail_rate_pct,
        "error_rate_pct": error_rate_pct,
        "skip_rate_pct": skip_rate_pct,
        "error_tables": error_cnt,
        "failed_only_tables": failed_only,
        "human_duration": format_duration_human(result.total_duration_seconds),
        "human_bytes_scanned": format_bytes_human(result.total_bytes_scanned),
        "tier1_passed": t1_pass,
        "tier1_total": t1_tot,
        "tier1_pct": round((t1_pass / t1_tot) * 100.0, 1) if t1_tot > 0 else 0.0,
        "tier2_passed": t2_pass,
        "tier2_total": t2_tot,
        "tier2_pct": round((t2_pass / t2_tot) * 100.0, 1) if t2_tot > 0 else 0.0,
        "tier3_passed": t3_pass,
        "tier3_total": t3_tot,
        "tier3_pct": round((t3_pass / t3_tot) * 100.0, 1) if t3_tot > 0 else 0.0,
        "donut": {
            "circ": circ,
            "pass_len": pass_len,
            "fail_len": fail_len,
            "err_len": err_len,
            "skip_len": skip_len,
            "fail_offset": -pass_len,
            "err_offset": -(pass_len + fail_len),
            "skip_offset": -(pass_len + fail_len + err_len),
        },
        "top_duration_bars": top_duration_bars,
    }


def generate_html_report(
    result: BatchValidationResult,
    output_path: Union[str, Path],
) -> Path:
    """Render the self-contained audit-ready SIT HTML report."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=True,
    )
    template = env.get_template("sit_report.html.j2")
    analytics = compute_report_analytics(result)
    rendered_html = template.render(result=result, analytics=analytics)

    with open(out_file, "w", encoding="utf-8") as f:
        f.write(rendered_html)

    return out_file
