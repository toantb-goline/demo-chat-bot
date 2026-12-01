"""Run the sample set through the correction feature and write a report.

Usage (from repo root):
    python web/scripts/eval_samples.py                       # all samples, student + teacher
    python web/scripts/eval_samples.py --model gemini-3.5-flash-lite
    python web/scripts/eval_samples.py --files               # also run files in web/samples/files
    python web/scripts/eval_samples.py --ids s01 s04 --roles student

Writes web/results/<timestamp>.json and web/results/<timestamp>.md.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from attachments import SUPPORTED_EXTS, AttachmentError, LocalFile, process_upload  # noqa: E402
from config import ERROR_LABELS_VI, RESULTS_DIR, SAMPLES_DIR, get_settings  # noqa: E402
from correction import JSONFormatError, request_correction_raw, validate  # noqa: E402
from llm_client import LLMError  # noqa: E402

THRESHOLDS = {"json_valid": 0.95, "original_match": 0.95, "detection": 0.80, "max_false_positives": 1}


def detected(expected: str, reported: list[str]) -> bool:
    exp = expected.lower()
    return any(exp in r.lower() or r.lower() in exp for r in reported if r.strip())


def run_one(text: str, attachments: list, task: str, role: str, model: str | None) -> dict:
    start = time.perf_counter()
    record: dict = {"role": role, "json_valid": False, "api_error": False, "calls": 0}
    try:
        raw, calls = request_correction_raw(text, attachments, task, role, "auto", False, model)
    except JSONFormatError as exc:  # the model answered with invalid JSON
        record.update(error=exc.message_vi, seconds=round(time.perf_counter() - start, 1))
        return record
    except LLMError as exc:  # overload, quota, network: not a prompt-quality problem
        record.update(error=exc.message_vi, api_error=True, seconds=round(time.perf_counter() - start, 1))
        return record
    base = raw.get("transcribed_text") or text
    originals = [e.get("original") for e in raw.get("errors") or [] if isinstance(e, dict)]
    originals = [o for o in originals if isinstance(o, str)]
    record.update(
        json_valid=True,
        calls=calls,
        raw_error_count=len(originals),
        matched_originals=sum(1 for o in originals if o and o in base),
        result=validate(raw, text),
        seconds=round(time.perf_counter() - start, 1),
    )
    return record


def summarize(runs: list[dict]) -> dict:
    answered = [r for r in runs if not r.get("api_error")]
    total = len(answered)
    valid = [r for r in answered if r["json_valid"]]
    raw_errors = sum(r.get("raw_error_count", 0) for r in valid)
    matched = sum(r.get("matched_originals", 0) for r in valid)
    exp_total = sum(len(r["expected_errors"]) for r in valid)
    exp_found = sum(len(r["detected"]) for r in valid)
    fp = [len(r["result"]["errors"]) for r in valid if not r["expected_errors"]]
    summary = {
        "runs": len(runs),
        "api_errors": len(runs) - total,
        "json_valid": len(valid) / total if total else 0,
        "json_first_try": sum(1 for r in valid if r["calls"] == 1) / total if total else 0,
        "original_match": matched / raw_errors if raw_errors else 1.0,
        "detection": exp_found / exp_total if exp_total else 1.0,
        "false_positive_max": max(fp) if fp else 0,
        "false_positive_total": sum(fp),
    }
    summary["passed"] = {
        "json_valid": summary["json_valid"] >= THRESHOLDS["json_valid"],
        "original_match": summary["original_match"] >= THRESHOLDS["original_match"],
        "detection": summary["detection"] >= THRESHOLDS["detection"],
        "false_positives": summary["false_positive_max"] <= THRESHOLDS["max_false_positives"],
    }
    return summary


def to_markdown(meta: dict, summary: dict, runs: list[dict], file_runs: list[dict]) -> str:
    pct = lambda v: f"{v * 100:.0f}%"  # noqa: E731
    ok = lambda b: "✅" if b else "❌"  # noqa: E731
    p = summary["passed"]
    lines = [
        f"# Báo cáo đánh giá prompt — {meta['timestamp']}",
        "",
        f"Model: `{meta['model']}` · Effort: `{meta['effort'] or '-'}` · Số lượt: {summary['runs']} "
        f"(lỗi API — quá tải/hạn mức, không tính vào chỉ số: {summary['api_errors']})",
        "",
        "| Chỉ số | Kết quả | Ngưỡng | Đạt |",
        "|---|---|---|---|",
        f"| JSON hợp lệ | {pct(summary['json_valid'])} (lần đầu {pct(summary['json_first_try'])}) | ≥ 95% | {ok(p['json_valid'])} |",
        f"| `original` khớp văn bản | {pct(summary['original_match'])} | ≥ 95% | {ok(p['original_match'])} |",
        f"| Phát hiện lỗi kỳ vọng | {pct(summary['detection'])} | ≥ 80% | {ok(p['detection'])} |",
        f"| Báo nhầm trên đoạn đúng (tối đa / tổng) | {summary['false_positive_max']} / {summary['false_positive_total']} | ≤ 1 mỗi đoạn | {ok(p['false_positives'])} |",
        "",
        "## Chi tiết (để giáo viên chấm tay)",
        "",
    ]
    for r in runs:
        lines += [f"### {r['id']} · {r['role']} · trình độ tham chiếu {r['level']}", "", f"> {r['text']}", ""]
        if not r["json_valid"]:
            lines += [f"**Lỗi:** {r.get('error')}", ""]
            continue
        res = r["result"]
        missed = [e for e in r["expected_errors"] if e not in r["detected"]]
        lines.append(f"Trình độ ước tính: **{res['estimated_level'] or '-'}** · {r['seconds']}s · {r['calls']} lượt gọi")
        if missed:
            lines.append(f"⚠️ Bỏ sót: {', '.join(missed)}")
        if not r["expected_errors"] and res["errors"]:
            lines.append(f"⚠️ Đoạn đúng nhưng báo {len(res['errors'])} lỗi")
        lines.append("")
        for e in res["errors"]:
            lines.append(f"- [{ERROR_LABELS_VI[e['type']]}] \"{e['original']}\" → \"{e['correction']}\" — {e['explanation_vi']}")
        for s in res["suggestions"]:
            lines.append(f"- 🌱 \"{s['original']}\" → \"{s['improved']}\" — {s['reason_vi']}")
        lines += ["", f"Nhận xét: {res['overall_feedback_vi']}"]
        if res.get("teacher"):
            lines += [f"Điểm: {res['teacher']['scores']}", f"Nhận xét gửi học sinh: {res['teacher']['comment_for_student_vi']}"]
        lines.append("")
    if file_runs:
        lines += ["## Mẫu file / ảnh", ""]
        for r in file_runs:
            lines.append(f"### {r['file']} ({r.get('kind', '?')})")
            if not r.get("json_valid"):
                lines += [f"**Lỗi:** {r.get('error')}", ""]
                continue
            res = r["result"]
            if res.get("transcribed_text"):
                lines += ["", "Văn bản nhận dạng:", "", f"> {res['transcribed_text']}"]
            lines.append("")
            for e in res["errors"]:
                lines.append(f"- [{ERROR_LABELS_VI[e['type']]}] \"{e['original']}\" → \"{e['correction']}\"")
            lines += ["", f"Nhận xét: {res['overall_feedback_vi']}", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="override MODEL without editing .env")
    parser.add_argument("--roles", nargs="+", default=["student", "teacher"], choices=["student", "teacher"])
    parser.add_argument("--ids", nargs="+", help="only run these sample ids")
    parser.add_argument("--files", action="store_true", help="also run files in web/samples/files")
    parser.add_argument("--delay", type=float, default=0, help="seconds to wait between calls (free-tier rate limits)")
    args = parser.parse_args()

    settings = get_settings()
    if not settings.api_key:
        print(f"❌ Thiếu {settings.key_var}. Điền vào .env rồi chạy lại.")
        return 1
    if settings.key_problem():
        print("❌ " + settings.key_problem().replace("`", ""))
        return 1
    if settings.mock_llm:
        print("❌ MOCK_LLM=true: kết quả sẽ là nội dung mẫu. Đặt MOCK_LLM=false rồi chạy lại.")
        return 1
    model = args.model or settings.model

    samples = json.loads((SAMPLES_DIR / "paragraphs.json").read_text(encoding="utf-8"))
    if args.ids:
        samples = [s for s in samples if s["id"] in args.ids]

    runs = []
    for sample in samples:
        for role in args.roles:
            print(f"→ {sample['id']} [{role}] ...", end=" ", flush=True)
            time.sleep(args.delay)
            record = run_one(sample["text"], [], sample["task"], role, model)
            record.update(id=sample["id"], level=sample["level"], text=sample["text"],
                          expected_errors=sample["expected_errors"])
            reported = [e["original"] for e in record["result"]["errors"]] if record["json_valid"] else []
            record["detected"] = [e for e in sample["expected_errors"] if detected(e, reported)]
            runs.append(record)
            print(f"{len(reported)} lỗi, {record['seconds']}s" if record["json_valid"] else f"LỖI: {record['error']}")

    file_runs = []
    if args.files:
        for path in sorted((SAMPLES_DIR / "files").glob("*")):
            if path.suffix.lower().lstrip(".") not in SUPPORTED_EXTS:
                continue
            print(f"→ file {path.name} ...", end=" ", flush=True)
            try:
                att = process_upload(LocalFile(path), settings)
            except AttachmentError as exc:
                file_runs.append({"file": path.name, "error": exc.message_vi})
                print(exc.message_vi)
                continue
            text = "" if att.is_binary else (att.text or "")[: settings.max_input_chars]
            time.sleep(args.delay)
            record = run_one(text, [att], "", "student", model)
            record.update(file=path.name, kind=att.kind)
            file_runs.append(record)
            print(f"{att.kind}, {record['seconds']}s" if record["json_valid"] else f"LỖI: {record['error']}")

    summary = summarize(runs) if runs else {}
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    meta = {"timestamp": timestamp, "model": model, "provider": settings.provider, "effort": settings.effort}
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = RESULTS_DIR / f"{timestamp}.json"
    md_path = RESULTS_DIR / f"{timestamp}.md"
    json_path.write_text(json.dumps({"meta": meta, "summary": summary, "runs": runs, "files": file_runs},
                                    ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(to_markdown(meta, summary, runs, file_runs) if runs else "", encoding="utf-8")

    if summary:
        print()
        print(f"Lỗi API (không tính): {summary['api_errors']}/{summary['runs']} · "
              f"JSON hợp lệ: {summary['json_valid']:.0%} · original khớp: {summary['original_match']:.0%} · "
              f"phát hiện: {summary['detection']:.0%} · báo nhầm tối đa: {summary['false_positive_max']}")
        print("Đạt tiêu chí 1.8" if all(summary["passed"].values()) else "Chưa đạt tiêu chí 1.8")
    print(f"Báo cáo: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
