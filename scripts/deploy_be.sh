#!/bin/bash
# Azure 인도 VM(patpat-demo-india)의 BE 배포 스크립트. 로컬에서 실행하지 않는다.
# 쓰는 법: 아래 branch·target(배포할 커밋, GitHub에 push돼 있어야 함)·previous(현재 서버 /opt/patpat/.backend-release 값)를 바꾼 뒤
#   az vm run-command invoke -g PATPAT-DEMO-RG -n patpat-demo-india --command-id RunShellScript --scripts @scripts/deploy_be.sh
# 하는 일: 잠금 → 현재 릴리스 확인 → GitHub에서 clone → DB 백업(/var/backups/patpat) → DB 사본으로 리허설 → app·rules 교체 → 재시작·확인, 실패하면 자동 복구.
# 리허설의 마이그레이션·API 확인(015~019, 분기 관찰일지 한 단락 표, 아이 개월 수, area-journals·details 경로)은 배포 내용에 맞게 고친다.
# 2026-12-07 배포: 3853958(알림장에서 영역 이야기 빼기, 옛 규칙 연결 풀기, 서버의 알림장용 영역 코드 지우기), 이어서 dfc775a(장소·시간 확인 질문의 조사 고침 24ca812 포함). 같은 날 efd5119(분기 영역 관찰일지를 알림장에서 골라 쓰기). 2026-12-08 4796098(분기 전체 알림장에서 고르기, 맞는 내용 없으면 알려 주기). 2026-12-09 650521a(분기 영역 관찰일지를 관찰 → 교사의 지원 → 평가 → 추후 계획 순서로, 멘토 피드백). 2026-12-10 e701452(역질문에 가명 ID I01 대신 아이 이름). 다음 배포의 previous는 e701452...다.
set -euo pipefail
umask 077
root=/opt/patpat
be=$root/BE
service=patpat.service
owner=azureuser
python_exe=$be/.venv/bin/python
branch=ops/request-trace
target=e70145294a3fdde513c394c56037757f52e600ba
previous=650521a842c130b25ab7da5d1c08c08e7f566e69
short=${target:0:7}

exec 9>"$root/.backend-deploy.lock"
flock -n 9

check_api() {
  curl -fsS --max-time 8 http://127.0.0.1:8000/api/v2/openapi.json | "$python_exe" -c 'import json,sys; d=json.load(sys.stdin); p=d["paths"]; assert "force" in d["components"]["schemas"]["AreaJournalAutoDraft"]["properties"]; assert "post" in p["/children/{child_id}/journal/weekly/draft"]; assert "post" in p["/sessions/{session_id}/generate"]; assert "post" in p["/children/{child_id}/area-journals/draft"]; assert "post" in p["/children/{child_id}/area-journals/auto-draft"]; assert "patch" in p["/children/{child_id}/details"]'
}

current=$(cat "$root/.backend-release")
if [ "$current" = "$target" ]; then check_api; echo "BACKEND_READY $target"; exit 0; fi
if [ "$current" != "$previous" ]; then echo "Unexpected live release: $current"; exit 1; fi
curl -fsS --max-time 8 http://127.0.0.1:8000/health >/dev/null

work=$(mktemp -d "$root/.deploy-$short.XXXXXX")
mkdir "$work/previous"
armed=0
rollback() {
  rc=$?
  trap - EXIT
  if [ "$rc" -ne 0 ] && [ "$armed" -eq 1 ]; then
    echo 'Validation failed; restoring the previous backend files.'
    set +e
    systemctl stop "$service"
    for item in app rules; do
      if [ -d "$work/previous/$item" ]; then
        if [ -d "$be/$item" ]; then mv "$be/$item" "$work/failed-$item"; fi
        mv "$work/previous/$item" "$be/$item"
      fi
    done
    systemctl start "$service"
  fi
  exit "$rc"
}
trap rollback EXIT

GIT_TERMINAL_PROMPT=0 git -c credential.helper= clone -q --depth=1 --branch "$branch" https://github.com/wkdus0608/PatPat.git "$work/candidate"
test "$(git -C "$work/candidate" rev-parse HEAD)" = "$target"
src="$work/candidate/BE"
for item in app rules; do test -d "$be/$item" && test ! -L "$be/$item" && test -d "$src/$item"; done

install -d -m 700 /var/backups/patpat
backup=$(mktemp "/var/backups/patpat/pre-$short.XXXXXX.sqlite3")
pid=$(systemctl show "$service" -p MainPID --value)
test "$pid" -gt 1
"$python_exe" - "$pid" "$backup" <<'PY'
from pathlib import Path
from urllib.parse import quote
import os, sqlite3, sys
pid, backup = sys.argv[1:]
env = dict(entry.split(b"=", 1) for entry in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in entry)
database = Path(os.fsdecode(env.get(b"PATPAT_DATABASE_PATH", b"/opt/patpat/BE/data/patpat.sqlite3")))
if not database.is_absolute():
    database = Path("/opt/patpat/BE") / database
assert database.is_file(), "Live database is missing"
with sqlite3.connect(f"file:{quote(str(database))}?mode=ro", uri=True, timeout=10) as db:
    with sqlite3.connect(backup, timeout=10) as copy:
        db.backup(copy)
        assert copy.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert copy.execute("SELECT 1 FROM schema_extensions WHERE name='015_weekly_journal'").fetchone()
print("Live SQLite backup verified")
PY

# Rehearsal: the new code starts on a copy of the live database (no AI key needed)
cp "$backup" "$work/rehearsal.sqlite3"
(
  cd "$src"
  PATPAT_DATABASE_PATH="$work/rehearsal.sqlite3" PATPAT_AUDIO_PATH="$work/audio" PATPAT_AI_PROVIDER=fake \
    PYTHONDONTWRITEBYTECODE=1 "$python_exe" - <<'PY'
from app.main import app
with app.state.database.connect() as connection:
    assert connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    assert not connection.execute("PRAGMA foreign_key_check").fetchall()
    for name in ("015_weekly_journal", "016_child_age_months", "017_session_settled_questions", "018_area_journals",
                 "019_area_journal_paragraph"):
        assert connection.execute("SELECT 1 FROM schema_extensions WHERE name=?", (name,)).fetchone(), name
    columns = {row[1] for row in connection.execute("PRAGMA table_info(area_journals)")}
    assert "content" in columns and "development" not in columns, columns
    assert "age_months" in {row[1] for row in connection.execute("PRAGMA table_info(child_profiles)")}
v2 = next(route.app for route in app.routes if getattr(route, "path", None) == "/api/v2")
paths = v2.openapi()["paths"]
assert "post" in paths["/children/{child_id}/journal/weekly/draft"]
assert "post" in paths["/children/{child_id}/area-journals/draft"] and "patch" in paths["/children/{child_id}/details"]
assert "/sessions/{session_id}/blocks/{block_id}/suggest-areas" not in paths, "the area suggestion route should be gone"
from app.rules.loader import AREA_JOURNAL_RULES, NOTICE_RULES
assert "observation/area_guide.md" in AREA_JOURNAL_RULES and not any("area" in name for name in NOTICE_RULES), NOTICE_RULES
from app.pipeline.service import _topic
assert _topic("장소") == "장소는" and _topic("시간") == "시간은", "place/time question particles"
assert "post" in paths["/children/{child_id}/area-journals/auto-draft"], "one-click area journal route"
from app.ai.types import AITask
from app.journal.area import split_notice
assert AITask.AREA_JOURNAL_AUTO.value == "area_journal_auto"
parts = split_notice("공통 글\n\n아이 글\n\n특이사항\n다친 일", "공통 글")
assert parts["common"] == "공통 글" and parts["own"] == "아이 글" and parts["special"].startswith("특이사항"), parts
from app.ai import schemas
from app.journal.area import NOTICE_CANDIDATES, candidate_parts
assert NOTICE_CANDIDATES == 130 and "fits" in schemas.AREA_JOURNAL_AUTO_SCHEMA["required"], "whole quarter, nothing-fits answer"
assert "force" in v2.openapi()["components"]["schemas"]["AreaJournalAutoDraft"]["properties"]
assert candidate_parts({"common": "첫 문장. 둘째 문장.", "own": "아이 글", "special": ""})["common"] == "첫 문장."
from app.ai import observations
assert observations.FRIEND_LABELS == "friend_labels"
from app.ai import prompts
from app.journal.area import formal_teacher
assert "관찰한 행동 → 교사의 지원 → 평가 → 추후 계획" in prompts.AREA_JOURNAL_PREFACE and "발달 수준 → 교사의 지원" not in prompts.AREA_JOURNAL_PREFACE
guide = open("rules/observation/area_guide.md", encoding="utf-8").read()
assert "3. 평가:" in guide and "4. 추후 계획:" in guide and "1. 발달 수준:" not in guide, "area journal order"
assert formal_teacher("선생님을 올려다보며 웃음.") == "교사를 올려다보며 웃음." and formal_teacher("“선생님, 이거 봐요!”") == "“선생님, 이거 봐요!”"
from app.ai.text_privacy import TextPrivacy
child = "64ee8f9a-b185-4213-a7a3-45644fbab480"
privacy = TextPrivacy([(child, "가상서준")], "가상교사", None)
privacy.encode(child)
assert privacy.decode("I01이 귤을 먹지 않음") == f"⟦C:{child}⟧이 귤을 먹지 않음", "child id alias in a question"
print("Rehearsal on a copy of the live database completed")
PY
)
rm -rf "$work/rehearsal.sqlite3" "$work/rehearsal.sqlite3-shm" "$work/rehearsal.sqlite3-wal" "$work/audio"

chown -R "$owner:$(id -gn "$owner")" "$src/app" "$src/rules"
armed=1
systemctl stop "$service"
for item in app rules; do mv "$be/$item" "$work/previous/$item"; mv "$src/$item" "$be/$item"; done
systemctl start "$service"
attempt=0
until curl -fsS --max-time 2 http://127.0.0.1:8000/health >/dev/null 2>&1; do
  attempt=$((attempt + 1)); test "$attempt" -lt 25; sleep 1
done
systemctl is-active --quiet "$service"
check_api
printf '%s\n' "$target" > "$work/backend-release"
mv "$work/backend-release" "$root/.backend-release"
armed=0
echo "BACKEND_READY $target"
