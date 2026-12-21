"""Prepare and validate an issued stock-count catalogue through StockDay."""
import argparse
import json
import os
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ORIGIN = "https://paasrtsm-project.onrender.com/api"
RENDER_SERVICE = "srv-d6c0sd0gjchc73fvup5g"
BRANCHES = ("001", "003", "004", "005")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def branch_key(branch, *, force_render=False):
    name = f"STOCK_COUNT_{branch}_JOB_SUBMIT_KEY"
    key = None if force_render else os.environ.get(name)
    if not key:
        render_key = os.environ.get("RENDER_API_KEY")
        require(render_key, f"Missing scoped StockDay credential for {branch}")
        request = Request(f"https://api.render.com/v1/services/{RENDER_SERVICE}/env-vars/{name}",
                          headers={"Authorization": "Bearer " + render_key})
        with urlopen(request, timeout=20) as response:
            key = json.load(response)["value"]
    require(len(key) >= 32, "Invalid StockDay credential")
    return key


def api(branch, key, route, body=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"X-Stock-Count-Job-Key": key}
    if data is not None:
        headers["Content-Type"] = "application/json"
    with urlopen(Request(f"{ORIGIN}/stock-count-jobs-{branch}{route}", headers=headers, data=data),
                 timeout=45) as response:
        return json.load(response)


def write_new(path, data):
    with path.open("x", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)


def snapshot(branch, run, key):
    data = api(branch, key, f"/snapshot/{run}")
    require((data["branch_code"], data["warehouse_code"], str(data["sync_run_id"])) ==
            (branch, "001", run), "Snapshot scope mismatch")
    return data


def prepare(args, key):
    dest = args.output
    dest.mkdir(parents=True, exist_ok=True)
    try:
        data = snapshot(args.branch, args.run, key)
        reference = api(args.branch, key, f"/snapshot/{args.run}/catalogue-reference")
    except HTTPError as error:
        # Retry the read-only requests once if a cached submit key has been rotated.
        name = f"STOCK_COUNT_{args.branch}_JOB_SUBMIT_KEY"
        if error.code != 401 or not os.environ.get(name) or not os.environ.get("RENDER_API_KEY"):
            raise
        key = branch_key(args.branch, force_render=True)
        data = snapshot(args.branch, args.run, key)
        reference = api(args.branch, key, f"/snapshot/{args.run}/catalogue-reference")
    require(str(reference["syncRunId"]) == args.run, "Catalogue reference belongs to another run")
    indexed = {(r["productCode"], r["barcode"]): r for r in data["rows"]}
    known = {}
    for row in reference["matched"]:
        original = indexed[(row["productCode"], row["barcode"])]
        require(row["unit"] == original["unit"] and row["subtype"], "Invalid historical identity")
        known[(row["productCode"], row["barcode"])] = row
    review = [r for pair, r in indexed.items() if pair not in known]
    changes = [{"productCode": row["productCode"], "barcode": row["barcode"],
                "category": row["category"], "subtype": row["subtype"]} for row in known.values()]
    require(len(changes) + len(review) == len(data["rows"]), "Incomplete reference coverage")
    write_new(dest / "snapshot.json", data)
    write_new(dest / "reference.json", reference)
    write_new(dest / "known-corrections.json", changes)
    write_new(dest / "needs-review.json", review)
    write_new(dest / "category-changes.json", [
        {"productCode": row["productCode"], "barcode": row["barcode"],
         "previousCategory": indexed[(row["productCode"], row["barcode"])]["category"],
         "proposedCategory": row["category"]}
        for row in known.values()
        if row["category"] != indexed[(row["productCode"], row["barcode"])]["category"]
    ])
    print(json.dumps({"rows": len(indexed), "matched": len(known), "review": len(review),
                      "conflicts": len(reference["conflicts"])}, ensure_ascii=False))


def preflight(args, key):
    # This route creates only a catalogue check. No count save authorization
    # exists for this kind of job, even when the installed receiver sees count Preview.
    job = api(args.branch, key, f"/snapshot/{args.run}/catalogue-preflight",
              {"requestId": args.request_id or str(uuid.uuid4())})
    job_id = job["jobId"]
    require(job["kind"] == "catalogue" and str(job["syncRunId"]) == args.run, "Wrong catalogue job")
    print(json.dumps({"jobId": job_id, "status": job["status"]}), flush=True)
    # Poll the same job. If interrupted, use --job-id rather than creating duplicates.
    return wait_for_preflight(args, key, job_id)


def wait_for_preflight(args, key, job_id):
    deadline = time.monotonic() + args.timeout
    while True:
        job = api(args.branch, key, f"/{job_id}")
        require(job["kind"] == "catalogue" and str(job["syncRunId"]) == args.run and
                job["phase"] == "preview", "Wrong catalogue job or phase")
        if job["status"] not in ("queued", "leased"):
            write_new(args.output, job)
            print(json.dumps({"jobId": job_id, "status": job["status"], "preview": job.get("preview")},
                             ensure_ascii=False))
            return
        require(time.monotonic() < deadline, f"Catalogue job still pending: {job_id}")
        time.sleep(5)


def confirm(args, key):
    data = snapshot(args.branch, args.run, key)
    corrections = json.loads(args.corrections.read_text(encoding="utf-8-sig"))
    require(isinstance(corrections, list), "Expected approved corrections array")
    expected = {(r["productCode"], r["barcode"]) for r in data["rows"]}
    supplied = {(r["productCode"], r["barcode"]) for r in corrections}
    require(len(corrections) == len(supplied) and supplied == expected,
            "The approved catalogue must cover the snapshot exactly, including explicitly blank subtypes")
    result = api(args.branch, key, f"/snapshot/{args.run}/confirm-catalog",
                 {"confirmed": True, "corrections": corrections, "preflightJobId": args.job_id})
    require(result["correctedRows"] == len(expected), "Incomplete catalogue confirmation")
    effective = snapshot(args.branch, args.run, key)
    require(effective.get("catalogConfirmedAt"), "Catalogue not confirmed on readback")
    for row in effective["rows"]:
        require(not row["reviewReasons"], f"Catalogue still under review: {row['productCode']}")
    by_key = {(r["productCode"], r["barcode"]): r for r in corrections}
    require(all((r["category"], r.get("subtype") or None) ==
                (by_key[(r["productCode"], r["barcode"])]["category"],
                 by_key[(r["productCode"], r["barcode"])].get("subtype") or None)
                for r in effective["rows"]), "Catalogue readback differs from approved values")
    write_new(args.output, effective)
    print(json.dumps({"rows": len(expected), "confirmedAt": result["confirmedAt"],
                      "blankSubtypes": sum(not r.get("subtype") for r in effective["rows"])}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", choices=BRANCHES, required=True)
    parser.add_argument("--run", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("reference")
    p.add_argument("output", type=Path)
    p = sub.add_parser("preflight")
    p.add_argument("output", type=Path)
    p.add_argument("--request-id")
    p.add_argument("--job-id")
    p.add_argument("--timeout", type=int, default=180)
    p = sub.add_parser("confirm")
    p.add_argument("--job-id", required=True)
    p.add_argument("corrections", type=Path)
    p.add_argument("output", type=Path)
    args = parser.parse_args()
    key = branch_key(args.branch)
    if args.command == "reference":
        prepare(args, key)
    elif args.command == "preflight":
        if args.job_id:
            wait_for_preflight(args, key, args.job_id)
        else:
            preflight(args, key)
    else:
        confirm(args, key)
