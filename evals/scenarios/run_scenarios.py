"""Run fictional teacher scenarios through the same v2 API calls the app makes, with the server's real settings.

Every AI request is written to logs/trace.jsonl like any other use of the product (teammate use, demos and
scenario runs count as real use in this course). The database is a separate file so development data stays
untouched. The answers to the product's questions are written by a person playing the teacher.

    set -a && . ./.env && set +a                                   # from the repository root
    python evals/scenarios/run_scenarios.py start  --db <file> [--plan <json>]  # class, children, sessions, generate
    python evals/scenarios/run_scenarios.py show   --db <file>    # questions (with flag ids) and notices
    python evals/scenarios/run_scenarios.py answer --db <file> --answers <answers.json>
    python evals/scenarios/run_scenarios.py confirm --db <file>   # confirm every draft, wait for the journals
    python evals/scenarios/run_scenarios.py journal --db <file>   # observation journal per child
    python evals/scenarios/run_scenarios.py revise --db <file> --session D1-보통날 --child 하윤 --instruction "..."

answers.json: {"<session key>": {"<flag_id>": "<answer>" | null | {"areas": [...]}}, ...}; null skips the question.
"""

import argparse
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "BE"))

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.manage import create_teacher  # noqa: E402

SCENARIOS = Path(__file__).with_name("scenarios.json")
V2 = "/api/v2"
LOGIN = {"login_id": "scenario-teacher", "password": "scenario-fixture-passphrase"}


class Run:
    def __init__(self, client: TestClient, state_path: Path):
        self.client = client
        self.state_path = state_path
        self.state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}

    def save(self):
        self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")

    def call(self, method, path, **kwargs):
        response = self.client.request(method, path, **kwargs)
        if not response.is_success:
            raise SystemExit(f"{method} {path}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    def wait(self, job):
        while job and job["status"] in ("queued", "running"):
            time.sleep(1)
            job = self.call("GET", f"{V2}/jobs/{job['job_id']}")
        return job

    def session(self, key):
        return self.call("GET", f"{V2}/sessions/{self.state['sessions'][key]}")


@contextmanager
def opened(db: Path):
    settings = replace(get_settings(), database_path=str(db), jobs_inline=False)
    if settings.ai_provider != "fake" and not settings.anthropic_api_key:
        raise SystemExit("ANTHROPIC_API_KEY가 없습니다. 저장소 루트에서 set -a && . ./.env && set +a 를 먼저 실행하세요.")
    app = create_app(settings)
    with TestClient(app) as client:
        run = Run(client, db.with_suffix(".state.json"))
        if run.state.get("teacher_created"):
            token = run.call("POST", "/api/v1/auth/login", json=LOGIN)["access_token"]
            client.headers["Authorization"] = "Bearer " + token
        yield app, run


def start(args):
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    with opened(args.db) as (app, run):
        if run.state.get("teacher_created"):
            raise SystemExit("이미 시작한 DB입니다. 새 --db 파일을 지정하세요.")
        create_teacher(app.state.database, LOGIN["login_id"], "가상 시나리오 교사", LOGIN["password"])
        run.state["teacher_created"] = True
        run.client.headers["Authorization"] = "Bearer " + run.call("POST", "/api/v1/auth/login", json=LOGIN)["access_token"]
        classroom = run.call("GET", f"{V2}/classrooms")["items"][0]
        run.call("PATCH", f"{V2}/classrooms/{classroom['classroom_id']}", json=plan["class"])
        run.call("PUT", f"{V2}/teacher/documents/writing_examples", json={"text": plan["writing_examples"]})
        run.state["children"] = {name: run.call("POST", "/api/v1/children", json={"name": name})["child_id"]
                                 for name in plan["children"]}
        run.state["sessions"], run.state["jobs"] = {}, {}
        for scenario in plan["sessions"]:
            session = run.call("POST", f"{V2}/sessions", json={"target_date": scenario["date"]})
            run.state["sessions"][scenario["key"]] = session["session_id"]
            for block in session["blocks"]:
                body = scenario["blocks"].get("common" if block["child_id"] is None else block["child_name"])
                if body:
                    run.call("PATCH", f"{V2}/sessions/{session['session_id']}/blocks/{block['block_id']}", json=body)
            job = run.call("POST", f"{V2}/sessions/{session['session_id']}/generate?manual_areas=true&prepare_journals=true")
            run.state["jobs"][scenario["key"]] = job["job_id"]
            run.save()
        for key, job_id in run.state["jobs"].items():
            job = run.wait(run.call("GET", f"{V2}/jobs/{job_id}"))
            print(f"{key}: 작업 {job['status']} {job.get('error_code') or ''} {json.dumps(job.get('result'), ensure_ascii=False)}")
        run.save()
    show(args)


def show(args):
    with opened(args.db) as (_, run):
        for key in run.state["sessions"]:
            session = run.session(key)
            print(f"\n===== {key} ({session['status']}) =====")
            for flag in session["flags"]:
                if flag["status"] == "open":
                    print(f"[질문 {flag['flag_id']}] ({flag['kind']}) {flag['question']} 선택지={flag.get('options')}")
            for row in session["notices"]:
                notice = run.call("GET", f"{V2}/notices/{row['notice_id']}")
                print(f"\n--- {row['child_name']} v{notice['version']} {notice['status']} "
                      f"(경고 {notice.get('warnings')}) ---\n{notice['text']}")


def answer(args):
    answers = json.loads(args.answers.read_text(encoding="utf-8"))
    with opened(args.db) as (_, run):
        for key, items in answers.items():
            body = []
            for flag_id, value in items.items():
                if isinstance(value, dict):
                    body.append({"flag_id": flag_id, **value})
                else:
                    body.append({"flag_id": flag_id, "answer": value})
            job = run.call("POST", f"{V2}/sessions/{run.state['sessions'][key]}/answers",
                           json={"answers": body, "skip_remaining": True})
            job = run.wait(job)
            print(f"{key}: 작업 {job['status']} {job.get('error_code') or ''} {json.dumps(job.get('result'), ensure_ascii=False)}")
    show(args)


def confirm(args):
    with opened(args.db) as (_, run):
        jobs = []
        for key in run.state["sessions"]:
            for row in run.session(key)["notices"]:
                notice = run.call("GET", f"{V2}/notices/{row['notice_id']}")
                if notice["status"] == "완료":
                    continue
                result = run.call("POST", f"{V2}/notices/{row['notice_id']}/confirm", json={"expected_version": notice["version"]})
                if result.get("journal_job"):
                    jobs.append((key, row["child_name"], result["journal_job"]))
        for key, name, job in jobs:
            job = run.wait(job)
            print(f"{key} {name}: 관찰일지 작업 {job['status']} {job.get('error_code') or ''}")


def journal(args):
    with opened(args.db) as (_, run):
        for name, child_id in run.state["children"].items():
            data = run.call("GET", f"{V2}/children/{child_id}/journal")
            print(f"\n===== {name} 관찰일지 =====")
            for day in data["days"]:
                print(f"[{day.get('observed_date')}] {json.dumps({k: v for k, v in day.items() if k != 'observed_date'}, ensure_ascii=False)[:1500]}")


def revise(args):
    with opened(args.db) as (_, run):
        row = next(item for item in run.session(args.session)["notices"] if item["child_name"] == args.child)
        notice = run.call("GET", f"{V2}/notices/{row['notice_id']}")
        revision = run.call("POST", f"{V2}/notices/{row['notice_id']}/revisions",
                            json={"base_version": notice["version"], "instruction": args.instruction})
        while revision["status"] in ("queued", "running", "pending"):
            time.sleep(1)
            revision = run.call("GET", f"{V2}/notices/{row['notice_id']}/revisions/{revision['revision_id']}")
        print(json.dumps(revision, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, func in (("start", start), ("show", show), ("confirm", confirm), ("journal", journal)):
        command = commands.add_parser(name)
        command.set_defaults(main=func)
    commands.choices["start"].add_argument("--plan", type=Path, default=SCENARIOS, help="시나리오 파일(기본 scenarios.json)")
    answer_cmd = commands.add_parser("answer")
    answer_cmd.add_argument("--answers", type=Path, required=True)
    answer_cmd.set_defaults(main=answer)
    revise_cmd = commands.add_parser("revise")
    revise_cmd.add_argument("--session", required=True)
    revise_cmd.add_argument("--child", required=True)
    revise_cmd.add_argument("--instruction", required=True)
    revise_cmd.set_defaults(main=revise)
    for command in commands.choices.values():
        command.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    os.chdir(ROOT)
    args.main(args)


if __name__ == "__main__":
    main()
