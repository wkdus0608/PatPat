"""Additive schema extensions for the notice-first flow.

The legacy tables are created by `Database.initialize` and tracked with
`PRAGMA user_version` (still 2). Existing code inserts into those tables with
positional VALUES, so the new features never ALTER them: they only add tables,
tracked by name in `schema_extensions`.
"""
import sqlite3

from app.core.timeutil import now_iso

MIGRATIONS: tuple[tuple[str, str], ...] = (
    (
        "001_profiles",
        """
        CREATE TABLE teacher_documents (
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            kind TEXT NOT NULL CHECK(kind IN ('writing_examples','record_format')),
            text TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (teacher_id, kind)
        );
        CREATE TABLE child_profiles (
            child_id TEXT PRIMARY KEY REFERENCES children(child_id),
            characteristics TEXT,
            gender TEXT,
            birth_date TEXT,
            classroom_id TEXT,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        "002_sessions",
        """
        CREATE TABLE classrooms (
            classroom_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            name TEXT NOT NULL,
            age_label TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX classrooms_teacher ON classrooms(teacher_id);
        CREATE TABLE writing_sessions (
            session_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id),
            target_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('writing','analyzing','asking','drafting','reviewing','failed')),
            snapshot TEXT,
            common_paragraph TEXT,
            review_json TEXT,
            rules_hash TEXT,
            model TEXT,
            error_code TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(teacher_id, classroom_id, target_date)
        );
        CREATE TABLE input_blocks (
            block_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES writing_sessions(session_id),
            child_id TEXT REFERENCES children(child_id),
            text TEXT NOT NULL DEFAULT '',
            areas TEXT NOT NULL DEFAULT '[]',
            place TEXT,
            time_text TEXT,
            absent INTEGER NOT NULL DEFAULT 0 CHECK(absent IN (0,1)),
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX input_blocks_child ON input_blocks(session_id, child_id) WHERE child_id IS NOT NULL;
        CREATE UNIQUE INDEX input_blocks_common ON input_blocks(session_id) WHERE child_id IS NULL;
        CREATE TABLE review_flags (
            flag_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES writing_sessions(session_id),
            seq INTEGER NOT NULL,
            kind TEXT NOT NULL,
            child_ids TEXT NOT NULL DEFAULT '[]',
            question TEXT NOT NULL,
            options TEXT NOT NULL DEFAULT '[]',
            answer TEXT,
            status TEXT NOT NULL CHECK(status IN ('open','answered','skipped')),
            created_at TEXT NOT NULL
        );
        CREATE INDEX review_flags_session ON review_flags(session_id, seq);
        CREATE TABLE jobs (
            job_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            kind TEXT NOT NULL,
            ref_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed')),
            error_code TEXT,
            error_message TEXT,
            result TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT
        );
        CREATE INDEX jobs_ref ON jobs(ref_id);
        """,
    ),
    (
        "003_notices",
        """
        CREATE TABLE notices (
            notice_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            session_id TEXT NOT NULL REFERENCES writing_sessions(session_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            target_date TEXT NOT NULL,
            version INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('작성중','검토중','완료')),
            generated_text TEXT NOT NULL,
            edited_text TEXT NOT NULL,
            needs_check INTEGER NOT NULL DEFAULT 0,
            incident INTEGER NOT NULL DEFAULT 0,
            warnings TEXT NOT NULL DEFAULT '[]',
            rules_hash TEXT,
            model TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            confirmed_at TEXT,
            UNIQUE(session_id, child_id)
        );
        CREATE INDEX notices_teacher_child ON notices(teacher_id, child_id, target_date);
        CREATE TABLE notice_history (
            notice_id TEXT NOT NULL REFERENCES notices(notice_id),
            version INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('generated','regenerated','manual_edit','confirm','adopt_revision')),
            text TEXT NOT NULL,
            status TEXT NOT NULL,
            revision_id TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (notice_id, version)
        );
        CREATE TABLE notice_revisions (
            revision_id TEXT PRIMARY KEY,
            notice_id TEXT NOT NULL REFERENCES notices(notice_id),
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            base_version INTEGER NOT NULL,
            instruction TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed')),
            candidate_text TEXT,
            error_code TEXT,
            job_id TEXT,
            created_at TEXT NOT NULL,
            adopted_at TEXT
        );
        CREATE INDEX notice_revisions_notice ON notice_revisions(notice_id);
        """,
    ),
    (
        "004_journal",
        """
        CREATE TABLE journal_entries (
            entry_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            session_id TEXT NOT NULL REFERENCES writing_sessions(session_id),
            block_id TEXT NOT NULL REFERENCES input_blocks(block_id),
            notice_id TEXT NOT NULL REFERENCES notices(notice_id),
            block_kind TEXT NOT NULL CHECK(block_kind IN ('common','individual')),
            observed_date TEXT NOT NULL,
            place TEXT,
            time_text TEXT,
            areas TEXT NOT NULL DEFAULT '[]',
            content TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('pending','ready','edited','failed')),
            error_code TEXT,
            included INTEGER NOT NULL DEFAULT 1 CHECK(included IN (0,1)),
            version INTEGER NOT NULL DEFAULT 1,
            source_notice_version INTEGER NOT NULL DEFAULT 1,
            source_hash TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(child_id, block_id)
        );
        CREATE INDEX journal_child_date ON journal_entries(teacher_id, child_id, observed_date);
        """,
    ),
    (
        "005_quick_notes",
        """
        CREATE TABLE quick_notes (
            note_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            note_date TEXT NOT NULL,
            child_id TEXT REFERENCES children(child_id),
            text TEXT NOT NULL,
            recording_id TEXT,
            imported_session_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX quick_notes_teacher_date ON quick_notes(teacher_id, note_date);
        """,
    ),
    (
        "006_ai_calls",
        """
        CREATE TABLE ai_calls (
            call_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL,
            session_id TEXT,
            task TEXT NOT NULL,
            model TEXT,
            rules_hash TEXT,
            status TEXT NOT NULL CHECK(status IN ('ok','error')),
            error_code TEXT,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            cache_creation_input_tokens INTEGER NOT NULL DEFAULT 0,
            cache_read_input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            latency_ms INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE INDEX ai_calls_session ON ai_calls(session_id);
        """,
    ),
    (
        "007_teacher_onboarding",
        """
        CREATE TABLE teacher_onboarding (
            teacher_id TEXT PRIMARY KEY REFERENCES teachers(teacher_id),
            step INTEGER NOT NULL CHECK(step BETWEEN 1 AND 5)
        );
        """,
    ),
    (
        "008_notice_unconfirm",
        """
        ALTER TABLE notices ADD COLUMN withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1));
        CREATE TABLE notice_history_next (
            notice_id TEXT NOT NULL REFERENCES notices(notice_id),
            version INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('generated','regenerated','manual_edit','confirm','unconfirm','adopt_revision')),
            text TEXT NOT NULL,
            status TEXT NOT NULL,
            revision_id TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (notice_id, version)
        );
        INSERT INTO notice_history_next SELECT notice_id, version, kind, text, status, revision_id, created_at FROM notice_history;
        DROP TABLE notice_history;
        ALTER TABLE notice_history_next RENAME TO notice_history;
        """,
    ),
    (
        "009_writing_preferences_and_journal_source",
        """
        CREATE TABLE teacher_writing_preferences (
            teacher_id TEXT PRIMARY KEY REFERENCES teachers(teacher_id),
            places TEXT NOT NULL DEFAULT '[]',
            times TEXT NOT NULL DEFAULT '[]'
        );
        ALTER TABLE journal_entries ADD COLUMN from_inputs INTEGER NOT NULL DEFAULT 0 CHECK(from_inputs IN (0,1));
        """,
    ),
    (
        "010_journal_day_edits",
        """
        CREATE TABLE journal_day_edits (
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            observed_date TEXT NOT NULL,
            content TEXT NOT NULL,
            version INTEGER NOT NULL,
            PRIMARY KEY (teacher_id, child_id, observed_date)
        );
        """,
    ),
    (
        "011_recording_drafts",
        """
        CREATE TABLE recording_transcripts (
            recording_id TEXT PRIMARY KEY REFERENCES recordings(recording_id),
            status TEXT NOT NULL CHECK(status IN ('running','ready','failed')),
            text TEXT
        );
        CREATE TABLE recording_drafts (
            session_id TEXT PRIMARY KEY REFERENCES writing_sessions(session_id),
            run_id TEXT NOT NULL UNIQUE,
            stage TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE TABLE notice_recording_sources (
            notice_id TEXT PRIMARY KEY REFERENCES notices(notice_id),
            payload TEXT NOT NULL
        );
        """,
    ),
    (
        "012_journal_word_output",
        """
        CREATE TABLE teacher_journal_templates (
            teacher_id TEXT PRIMARY KEY REFERENCES teachers(teacher_id),
            filename TEXT NOT NULL,
            revision TEXT NOT NULL,
            document BLOB NOT NULL
        );
        CREATE TABLE journal_outputs (
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            range_from TEXT NOT NULL,
            range_to TEXT NOT NULL,
            revision TEXT NOT NULL,
            text TEXT NOT NULL,
            word BLOB,
            PRIMARY KEY (teacher_id, child_id, range_from, range_to)
        );
        """,
    ),
    (
        "013_journal_word_revision",
        """
        ALTER TABLE journal_outputs ADD COLUMN word_revision TEXT;
        UPDATE journal_outputs SET word_revision=revision WHERE word IS NOT NULL;
        """,
    ),
    (
        "014_standalone_journal",
        """
        CREATE TABLE journal_entries_next (
            entry_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            session_id TEXT REFERENCES writing_sessions(session_id),
            block_id TEXT REFERENCES input_blocks(block_id),
            notice_id TEXT REFERENCES notices(notice_id),
            block_kind TEXT NOT NULL CHECK(block_kind IN ('common','individual')),
            observed_date TEXT NOT NULL,
            place TEXT,
            time_text TEXT,
            areas TEXT NOT NULL DEFAULT '[]',
            content TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('pending','ready','edited','failed')),
            error_code TEXT,
            included INTEGER NOT NULL DEFAULT 1 CHECK(included IN (0,1)),
            version INTEGER NOT NULL DEFAULT 1,
            source_notice_version INTEGER NOT NULL DEFAULT 1,
            source_hash TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            from_inputs INTEGER NOT NULL DEFAULT 0 CHECK(from_inputs IN (0,1)),
            classroom_id TEXT REFERENCES classrooms(classroom_id),
            UNIQUE(child_id, block_id),
            CHECK (
                (notice_id IS NOT NULL AND session_id IS NOT NULL AND block_id IS NOT NULL)
                OR (notice_id IS NULL AND session_id IS NULL AND block_id IS NULL AND block_kind='individual')
            )
        );
        INSERT INTO journal_entries_next (
            entry_id, teacher_id, child_id, session_id, block_id, notice_id, block_kind, observed_date,
            place, time_text, areas, content, status, error_code, included, version, source_notice_version,
            source_hash, created_at, updated_at, from_inputs
        ) SELECT
            entry_id, teacher_id, child_id, session_id, block_id, notice_id, block_kind, observed_date,
            place, time_text, areas, content, status, error_code, included, version, source_notice_version,
            source_hash, created_at, updated_at, from_inputs
        FROM journal_entries ORDER BY rowid;
        DROP TABLE journal_entries;
        ALTER TABLE journal_entries_next RENAME TO journal_entries;
        CREATE INDEX journal_child_date ON journal_entries(teacher_id, child_id, observed_date);
        CREATE UNIQUE INDEX journal_standalone_day
            ON journal_entries(teacher_id, child_id, observed_date) WHERE notice_id IS NULL;
        """,
    ),
    (
        "015_weekly_journal",
        """
        CREATE TABLE weekly_journal_saves (
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            observed_date TEXT NOT NULL,
            job_id TEXT NOT NULL REFERENCES jobs(job_id),
            selected_index INTEGER NOT NULL,
            evidence_hash TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            PRIMARY KEY (teacher_id, child_id, observed_date, evidence_hash)
        );
        """,
    ),
    (
        # 2026-12-04 mentor feedback: teachers know a child's age in months, not the birth date. The months are kept
        # with the day they were entered, so the age keeps counting up.
        "016_child_age_months",
        """
        ALTER TABLE child_profiles ADD COLUMN age_months INTEGER CHECK(age_months IS NULL OR age_months BETWEEN 0 AND 120);
        ALTER TABLE child_profiles ADD COLUMN age_months_as_of TEXT;
        """,
    ),
    (
        # 2026-12-04 mentor feedback: a teacher who notices a mistake after the drafts are made goes back to the notes,
        # fixes or adds to them and makes the drafts again. The answers already given are folded into the notes; the
        # sentences already asked about and those answers are kept here so the next round does not ask them again.
        "017_session_settled_questions",
        """
        ALTER TABLE writing_sessions ADD COLUMN settled_json TEXT;
        """,
    ),
    (
        # 2026-12-04 mentor feedback: a quarter needs one journal entry for each of the five areas per child, and each
        # entry runs development level (from the child's age in months) -> the teacher's support -> the child's
        # reaction -> the support to come. The memo is kept so the teacher can go back, fix it and write it again.
        "018_area_journals",
        """
        CREATE TABLE area_journals (
            entry_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            area TEXT NOT NULL CHECK(area IN ('신체운동·건강','의사소통','사회관계','예술경험','자연탐구')),
            observed_date TEXT NOT NULL,
            memo TEXT NOT NULL DEFAULT '',
            development TEXT NOT NULL,
            support TEXT NOT NULL,
            reaction TEXT NOT NULL,
            plan TEXT NOT NULL,
            age_months INTEGER,
            version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX area_journals_child_date ON area_journals(teacher_id, child_id, observed_date);
        """,
    ),
    (
        # 2026-12-05 user: an area journal entry is one connected paragraph, not four parts. Entries already written keep
        # their four parts joined in order.
        "019_area_journal_paragraph",
        """
        CREATE TABLE area_journals_paragraph (
            entry_id TEXT PRIMARY KEY,
            teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
            child_id TEXT NOT NULL REFERENCES children(child_id),
            area TEXT NOT NULL CHECK(area IN ('신체운동·건강','의사소통','사회관계','예술경험','자연탐구')),
            observed_date TEXT NOT NULL,
            memo TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL,
            age_months INTEGER,
            version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO area_journals_paragraph(
            entry_id, teacher_id, child_id, area, observed_date, memo, content, age_months, version, created_at, updated_at
        )
        SELECT entry_id, teacher_id, child_id, area, observed_date, memo,
               trim(trim(development) || ' ' || trim(support) || ' ' || trim(reaction) || ' ' || trim(plan)),
               age_months, version, created_at, updated_at
        FROM area_journals;
        DROP TABLE area_journals;
        ALTER TABLE area_journals_paragraph RENAME TO area_journals;
        CREATE INDEX area_journals_child_date ON area_journals(teacher_id, child_id, observed_date);
        """,
    ),
)


def _statements(script: str):
    for statement in script.split(";"):
        statement = statement.strip()
        if statement:
            yield statement


def apply_extensions(connection: sqlite3.Connection) -> None:
    """Run inside the caller's transaction; each migration is applied once."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_extensions (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    applied = {row[0] for row in connection.execute("SELECT name FROM schema_extensions")}
    for name, script in MIGRATIONS:
        if name in applied:
            continue
        for statement in _statements(script):
            connection.execute(statement)
        connection.execute("INSERT INTO schema_extensions VALUES (?, ?)", (name, now_iso()))
