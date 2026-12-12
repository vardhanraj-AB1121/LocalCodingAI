"""Generate a standalone local HTML report from a benchmark JSON file."""
import argparse
import html
import json
from pathlib import Path


def build_html(report: dict) -> str:
    title = html.escape(str(report.get("model", "Unknown model")))
    summary = report.get("summary", {})
    score = summary.get("pass_rate")
    valid = bool(summary.get("complete"))
    score_label = f"{score:.0%}" if score is not None and valid else "UNVERIFIED / INCOMPLETE"
    trs = []
    for item in report.get("results", []):
        status = html.escape(str(item.get("status", "unknown")))
        detail = html.escape(str(item.get("details", ""))[:900])
        trs.append("<tr><td>" + html.escape(str(item.get("id", ""))) +
                   f"</td><td>{status}</td><td>{item.get('tokens_per_second', '—')}</td><td><pre>{detail}</pre></td></tr>")
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>LocalCodingAI Stage 10: {title}</title>
<style>body{{font-family:system-ui;background:#0c1220;color:#edf2ff;margin:auto;max-width:1080px;padding:40px}}h1{{font-size:26px}}.box{{background:#182439;padding:24px;border-radius:12px}}table{{width:100%;border-collapse:collapse;margin-top:20px}}td,th{{padding:12px;border-bottom:1px solid #41506a;text-align:left;vertical-align:top}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;max-width:500px}}small{{color:#a3b0ca}}</style>
<h1>LocalCodingAI — Model Evaluation</h1><div class="box"><h2>{title}</h2><p>Behavioral test pass rate: <strong>{score_label}</strong></p><p>{html.escape(str(summary.get('note','')))}</p>
<small>Cases: {summary.get('total',0)} · Passed: {summary.get('passed',0)} · Infrastructure errors: {summary.get('infrastructure_errors',0)} · Average output speed: {summary.get('mean_output_tokens_per_second')} tokens/s</small></div>
<table><thead><tr><th>Task</th><th>Status</th><th>Tokens/s</th><th>Details</th></tr></thead><tbody>{''.join(trs)}</tbody></table>
<p><small>Small benchmark — not proof of general software engineering accuracy. Do not execute generated code outside the sandbox.</small></p></html>'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    data = json.loads(args.report.read_text(encoding="utf-8"))
    dest = args.report.with_suffix(".html")
    dest.write_text(build_html(data), encoding="utf-8")
    print(f"Open in your browser: {dest}")

if __name__ == "__main__":
    main()
