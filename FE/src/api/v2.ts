import { ApiError, createRequest, type Teacher } from './client';
import { hasNameToken, textNames, type RosterName } from './textNames';
import type { TeacherDocumentKind } from '../roster/teacherDocuments';
import type { WordTemplateUpload } from '../writing/wordTemplate';

export const OBSERVATION_AREAS = ['신체운동·건강', '의사소통', '사회관계', '예술경험', '자연탐구'] as const;
export type Area = typeof OBSERVATION_AREAS[number];
export type OnboardingStep = 1 | 2 | 3 | 4 | 5;
export type WritingPreferences = { places: string[]; times: string[] };
export type DateRange = { from: string | null; to: string | null };

export interface Classroom {
  classroom_id: string;
  name: string;
  age_label: string;
}

export interface ChildDetails {
  gender: string | null;
  birth_date: string | null;
  /** 오늘 기준 개월 수(서버가 입력한 날부터 자동으로 늘려 계산). 모르면 null. */
  age_months?: number | null;
}

export interface Block {
  block_id: string;
  child_id: string | null;
  child_name: string | null;
  is_common: boolean;
  text: string;
  areas: Area[];
  place: string | null;
  time_text: string | null;
  absent: boolean;
}

export type BlockEdit = Pick<Block, 'text' | 'areas' | 'place' | 'time_text' | 'absent'>;

export interface Flag {
  flag_id: string;
  kind: string;
  question: string;
  options: string[];
  status: 'open' | 'answered' | 'skipped';
}

export type ReviewAnswer = { flag_id: string; answer: string | null } | { flag_id: string; areas: Area[] };

export interface Job {
  job_id: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  error_code: string | null;
  result: (Partial<WeeklyJournalDraft> & {
    content?: string; failed?: { child_id: string; error_code: string }[]; age_months?: number | null;
    // 2026-12-07 알림장에서 골라 쓴 영역 관찰일지 초안: 고른 영역·알림장 날짜·근거 문장(memo)·근거 알림장
    area?: Area; observed_date?: string; memo?: string; source_notice_id?: string;
    // 2026-12-08 알림장에 맞는 내용이 없을 때: 글 없이 fits=false와 그 영역들
    fits?: boolean; areas?: Area[];
  }) | null;
}

export interface NoticeSummary {
  notice_id: string;
  child_id: string;
  child_name: string;
  version: number;
  status: '작성중' | '검토중' | '완료';
  needs_check: boolean;
  busy: boolean;
}

export interface Notice extends NoticeSummary {
  text: string;
  from_recording?: boolean;
  warnings: { code: string; word: string }[];
  needs_journal_update_choice: boolean;
}

export interface NoticeRevision {
  revision_id: string;
  status: Job['status'];
  job_id: string | null;
  candidate_text: string | null;
}

export interface WritingSession {
  session_id: string;
  classroom: Classroom;
  target_date: string;
  status: 'writing' | 'analyzing' | 'asking' | 'drafting' | 'reviewing' | 'failed';
  error_code: string | null;
  blocks: Block[];
  flags: Flag[];
  notices: NoticeSummary[];
  job: Job | null;
}

export interface RecordingCandidate {
  child_id: string;
  child_name: string;
  text: string;
  replaces_notice: boolean;
}

export interface RecordingRun {
  run_id: string;
  stage: 'transcribing' | 'transcription_failed' | 'analyzing' | 'asking' | 'drafting' | 'ready' | 'failed';
  initial: boolean;
  recording_ids: string[];
  child_ids: string[];
  flags: Flag[];
  failed_recordings: { recording_id: string; code: string }[];
  candidates: RecordingCandidate[];
  missing_children: string[];
  error_code: string | null;
}

export interface RecordingDraftState {
  used_recordings: Record<string, string[]>;
  run: RecordingRun | null;
}

export interface WeeklyJournalEvidence {
  date: string;
  evidence: string;
  place: string | null;
  time_text: string | null;
}

export interface WeeklyJournalEntry extends WeeklyJournalEvidence {
  area: Area;
  content: string;
  saved: boolean;
  teacher_answer?: string;
}

export interface WeeklyJournalQuestion extends WeeklyJournalEvidence {
  question: string;
}

export interface WeeklyJournalDraft {
  week_start: string;
  week_end: string;
  source_dates: number;
  entries: WeeklyJournalEntry[];
  questions: WeeklyJournalQuestion[];
}

export interface JournalEntry {
  entry_id: string;
  observed_date: string;
  block_kind: 'common' | 'individual';
  areas: Area[];
  place: string | null;
  time_text: string | null;
  content: string;
  status: 'pending' | 'ready' | 'edited' | 'failed';
  included: boolean;
  is_draft: boolean;
  version: number;
}

export interface JournalDayText {
  observed_date: string;
  content: string;
  areas: Area[];
  places: string[];
  times: string[];
}

export interface JournalDay extends JournalDayText {
  edit_version: number;
  revision: string;
  editable: boolean;
}

export interface JournalArchiveEntry extends JournalDayText {
  child_id: string;
  child_name: string;
}

export type JournalDayEdit = Pick<JournalDayText, 'observed_date' | 'content'> & { expected_revision: string };

export interface Journal {
  child: { child_id: string; name: string; gender: string | null; birth_date: string | null };
  items: JournalEntry[];
  days: JournalDay[];
  output_revision?: string | null;
  output_stale?: boolean;
}
export type JournalOutput = { text: string; revision: string; can_export_word: boolean };
export type JournalEdit = Pick<JournalEntry, 'content' | 'place' | 'time_text'>;
export type JournalObservation = JournalEdit & { areas: Area[] };
export type JournalCreate = JournalObservation & { observed_date: string };

// 2026-12-04 분기 영역 관찰일지: 분기마다 아이별 5영역, 한 건은 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원.
// 2026-12-05: 한 건은 문장이 모두 이어지는 한 단락(content)이고 네 칸으로 나누지 않는다.
export interface AreaJournalInput { area: Area; observed_date: string; memo: string; content: string }
export interface AreaJournalEntry extends AreaJournalInput {
  entry_id: string;
  child_id: string;
  age_months: number | null;
  version: number;
  created_at: string;
  updated_at: string;
}
export interface AreaJournalChild {
  child_id: string;
  name: string;
  age_months: number | null;
  filled_areas: Area[];
  entries: AreaJournalEntry[];
  notice_count: number; // 기간 안에 확정한 알림장 수(작성하기가 여기서 고른다)
}
export interface AreaJournalOverview { date_from: string; date_to: string; areas: Area[]; children: AreaJournalChild[] }
export type AreaJournalDraftInput = Pick<AreaJournalInput, 'area' | 'observed_date' | 'memo'>;
// 2026-12-07 사용자 요청: 영역·관찰일·메모를 입력하지 않는다. area는 비어 있는 영역 하나로 좁힐 때만 보낸다.
export interface AreaJournalAutoDraftInput {
  range: { from: string; to: string }; area?: Area; excludeNoticeIds?: string[];
  force?: boolean; // 맞는 내용이 없다고 한 뒤 '그래도 채워 쓰기'
}
const AREA_JOURNAL_TEXT_FIELDS = ['memo', 'content'] as const;

const id = encodeURIComponent;
const recordingDraftPath = (sessionId: string, runId?: string) =>
  '/sessions/' + id(sessionId) + '/recording-drafts' + (runId ? '/' + id(runId) : '');
function journalQuery(range?: DateRange, text = false) {
  const parts = text ? ['format=text'] : [];
  if (range?.from) parts.push('from=' + id(range.from));
  if (range?.to) parts.push('to=' + id(range.to));
  return parts.length ? '?' + parts.join('&') : '';
}

export function createV2Api(baseUrl: string, token: string | null, unauthorized?: (error: unknown) => void,
  roster?: () => Promise<RosterName[]>,
) {
  const request = createRequest(baseUrl, '/api/v2');
  let loading: Promise<ReturnType<typeof textNames>> | null = null;
  async function names() {
    if (!roster) return textNames([]);
    loading ??= roster().then(textNames).finally(() => { loading = null; });
    return loading;
  }
  let privacyCheck: Promise<void> | null = null;
  function verifyPrivacy(): Promise<void> {
    if (!roster) return Promise.resolve();
    privacyCheck ??= send<{ supported: boolean }>('/sessions/text-privacy').then(result => {
      if (result.supported !== true) throw new Error('텍스트 가명 처리를 지원하는 서버가 필요해요.');
    }).catch(error => {
      privacyCheck = null;
      if (error instanceof ApiError && error.status === 404) {
        throw new ApiError(0, 'TEXT_PRIVACY_UNAVAILABLE', '서버 업데이트 후 가명 처리로 작성할 수 있어요.');
      }
      throw error;
    });
    return privacyCheck;
  }
  function transform<T>(value: T, convert: (text: string) => string): T {
    if (typeof value === 'string') return convert(value) as T;
    if (Array.isArray(value)) return value.map(item => transform(item, convert)) as T;
    if (value && typeof value === 'object') {
      return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, transform(item, convert)])) as T;
    }
    return value;
  }
  async function protect<T>(value: T, owner?: string | null, enabled = true): Promise<T> {
    if (!roster || !enabled) return value;
    const [, codec] = await Promise.all([verifyPrivacy(), names()]);
    return transform(value, text => codec.encode(text, owner));
  }
  async function protectFields<T extends { text?: string; content?: string; place?: string | null; time_text?: string | null }>(
    value: T, owner?: string | null, enabled = true,
  ): Promise<T> {
    if (!roster || !enabled) return value;
    const [, codec] = await Promise.all([verifyPrivacy(), names()]);
    const result = { ...value };
    for (const field of ['text', 'content', 'place', 'time_text'] as const) {
      const text = value[field];
      if (typeof text === 'string') result[field] = codec.encode(text, owner);
    }
    return result;
  }
  /** 영역 관찰일지의 글 칸(메모와 단락)만 가명으로 바꾼다. 영역 이름과 날짜는 그대로 보낸다. */
  async function protectAreaText<T extends Partial<AreaJournalInput>>(value: T, owner: string): Promise<T> {
    if (!roster) return value;
    const [, codec] = await Promise.all([verifyPrivacy(), names()]);
    const result: Partial<AreaJournalInput> = { ...value };
    for (const field of AREA_JOURNAL_TEXT_FIELDS) {
      const text = value[field];
      if (typeof text === 'string') result[field] = codec.encode(text, owner);
    }
    return result as T;
  }
  const privateQuery = roster ? '?protect_text=true' : '';

  async function send<T>(
    path: string, method = 'GET', body?: unknown, responseType?: 'text' | 'arrayBuffer', timeoutMs?: number,
  ): Promise<T> {
    try {
      const value = await request(path, token, method, body, responseType, undefined, timeoutMs) as T;
      if (!roster || responseType === 'arrayBuffer' || !hasNameToken(JSON.stringify(value) ?? '')) return value;
      const codec = await names();
      return transform(value, codec.restore);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) unauthorized?.(error);
      throw error;
    }
  }

  return {
    signup: (login_id: string, display_name: string, password: string) =>
      send<Teacher>('/auth/signup', 'POST', { login_id, display_name, password }),
    onboarding: () => send<{ step: OnboardingStep }>('/onboarding'),
    saveOnboarding: (step: OnboardingStep) => send<{ step: OnboardingStep }>('/onboarding', 'PUT', { step }),
    writingPreferences: () => send<WritingPreferences>('/teacher/writing-preferences'),
    saveWritingPreferences: (value: WritingPreferences) => send<WritingPreferences>('/teacher/writing-preferences', 'PUT', value),
    classrooms: async () => (await send<{ items: Classroom[] }>('/classrooms')).items,
    saveClassroom: (classroom: { classroom_id: string; name: string; age_label?: string }) =>
      send<Classroom>('/classrooms/' + id(classroom.classroom_id), 'PATCH', {
        name: classroom.name, age_label: classroom.age_label,
      }),
    characteristics: async (childId: string) =>
      (await send<{ text: string | null }>('/children/' + id(childId) + '/characteristics')).text,
    saveCharacteristics: (childId: string, text: string) =>
      send<void>('/children/' + id(childId) + '/characteristics', 'PUT', { text }),
    childDetails: (childId: string) => send<ChildDetails>('/children/' + id(childId) + '/details'),
    saveChildDetails: (childId: string, details: Partial<ChildDetails>) =>
      send<ChildDetails>('/children/' + id(childId) + '/details', 'PATCH', details),
    teacherDocument: async (kind: TeacherDocumentKind) =>
      (await send<{ text: string | null }>('/teacher/documents/' + kind)).text,
    saveTeacherDocument: (kind: TeacherDocumentKind, text: string) =>
      send<void>('/teacher/documents/' + kind, 'PUT', { text }),
    journalTemplate: () => send<{ filename: string | null }>('/teacher/journal-template'),
    uploadJournalTemplate: ({ name, data }: WordTemplateUpload) =>
      send<{ filename: string }>('/teacher/journal-template?filename=' + id(name), 'POST', data, undefined, 60000),
    deleteJournalTemplate: () => send<void>('/teacher/journal-template', 'DELETE'),
    openSession: (target_date: string, classroom_id?: string) =>
      send<WritingSession>('/sessions', 'POST', { target_date, classroom_id }),
    session: (sessionId: string) => send<WritingSession>('/sessions/' + id(sessionId)),
    saveBlock: async (sessionId: string, blockId: string, edit: Partial<BlockEdit>, owner?: string | null, protectedText = true) =>
      send<Block>('/sessions/' + id(sessionId) + '/blocks/' + id(blockId), 'PATCH', await protectFields(edit, owner, protectedText)),
    generate: async (sessionId: string) => {
      await verifyPrivacy();
      return send<Job>('/sessions/' + id(sessionId) + '/generate?manual_areas=true' +
        (roster ? '&protect_text=true' : ''), 'POST');
    },
    recordingDraft: (sessionId: string) => send<RecordingDraftState>(recordingDraftPath(sessionId)),
    startRecordingDraft: (sessionId: string, recording_ids: string[], child_ids?: string[]) =>
      send<RecordingDraftState>(recordingDraftPath(sessionId), 'POST', { recording_ids, child_ids, prepare_journals: false }),
    resolveTranscriptions: (sessionId: string, runId: string, action: 'retry' | 'exclude') =>
      send<RecordingDraftState>(recordingDraftPath(sessionId, runId) + '/transcriptions/' + action, 'POST'),
    answerRecordingDraft: (sessionId: string, runId: string, answers: Record<string, string | null>) =>
      send<RecordingDraftState>(recordingDraftPath(sessionId, runId) + '/answers', 'POST', { answers }),
    applyRecordingDraft: (sessionId: string, runId: string, childId: string) =>
      send<RecordingDraftState>(recordingDraftPath(sessionId, runId) + '/children/' + id(childId) + '/apply', 'POST'),
    dismissRecordingDraft: (sessionId: string, runId: string) =>
      send<RecordingDraftState>(recordingDraftPath(sessionId, runId), 'DELETE'),
    answer: async (sessionId: string, answers: ReviewAnswer[]) => {
      await verifyPrivacy();
      return send<Job>('/sessions/' + id(sessionId) + '/answers' + privateQuery, 'POST', {
        answers: await Promise.all(answers.map(async answer =>
          'answer' in answer ? { ...answer, answer: await protect(answer.answer) } : answer)),
      });
    },
    reopen: (sessionId: string) => send<WritingSession>('/sessions/' + id(sessionId) + '/reopen', 'POST'),
    resumeReview: (sessionId: string) => send<WritingSession>('/sessions/' + id(sessionId) + '/resume', 'POST'),
    regenerateNotice: async (sessionId: string, childId: string) => {
      await verifyPrivacy();
      return send<Job>('/sessions/' + id(sessionId) + '/children/' + id(childId) + '/regenerate' + privateQuery, 'POST');
    },
    job: (jobId: string) => send<Job>('/jobs/' + id(jobId)),
    notice: (noticeId: string) => send<Notice>('/notices/' + id(noticeId)),
    saveNotice: async (noticeId: string, edited_text: string, expected_version: number, owner?: string, protectedText = true) =>
      send<Notice>('/notices/' + id(noticeId), 'PATCH', { edited_text: await protect(edited_text, owner, protectedText), expected_version }),
    confirmNotice: async (noticeId: string, expected_version: number) => {
      await verifyPrivacy();
      return send<{ notice: Notice; journal_job: Job | null }>('/notices/' + id(noticeId) + '/confirm?sync_journal=false' +
        (roster ? '&protect_text=true' : ''), 'POST', { expected_version });
    },
    unconfirmNotice: (noticeId: string, expected_version: number) =>
      send<Notice>('/notices/' + id(noticeId) + '/unconfirm', 'POST', { expected_version }),
    requestRevision: async (noticeId: string, instruction: string, base_version: number, owner?: string, protectedText = true) =>
      send<NoticeRevision>('/notices/' + id(noticeId) + '/revisions' + (protectedText ? privateQuery : ''), 'POST',
        { instruction: await protect(instruction, owner, protectedText), base_version }),
    revision: (noticeId: string, revisionId: string) =>
      send<NoticeRevision>('/notices/' + id(noticeId) + '/revisions/' + id(revisionId)),
    adoptRevision: (noticeId: string, revisionId: string, expected_version: number) =>
      send<Notice>('/notices/' + id(noticeId) + '/revisions/' + id(revisionId) + '/adopt', 'POST', { expected_version }),
    journal: (childId: string, range?: DateRange) => send<Journal>('/children/' + id(childId) + '/journal' + journalQuery(range)),
    draftWeeklyJournal: async (childId: string, week_of: string) => {
      await verifyPrivacy();
      return send<Job>('/children/' + id(childId) + '/journal/weekly/draft', 'POST', { week_of });
    },
    answerWeeklyJournal: async (childId: string, jobId: string, answers: Record<number, string>) =>
      send<Job>('/children/' + id(childId) + '/journal/weekly/' + id(jobId) + '/answers', 'POST', {
        answers: Object.fromEntries(await Promise.all(Object.entries(answers).map(async ([index, answer]) =>
          [index, await protect(answer, childId)]))),
      }),
    confirmWeeklyJournal: async (childId: string, jobId: string, entries: Record<number, string>) =>
      send<{ saved_dates: string[] }>('/children/' + id(childId) + '/journal/weekly/' + id(jobId) + '/confirm', 'POST', {
        entries: Object.fromEntries(await Promise.all(Object.entries(entries).map(async ([index, content]) =>
          [index, await protect(content, childId)]))),
      }),
    draftStandaloneJournal: async (childId: string, observation: JournalObservation) =>
      send<Job>('/children/' + id(childId) + '/journal/draft' + privateQuery, 'POST', await protectFields(observation, childId)),
    createJournal: async (childId: string, entry: JournalCreate) =>
      send<JournalEntry>('/children/' + id(childId) + '/journal', 'POST', await protectFields(entry, childId)),
    saveJournalDays: async (childId: string, days: JournalDayEdit[]) =>
      send<JournalDay[]>('/children/' + id(childId) + '/journal', 'PATCH', { days: await Promise.all(days.map(async day =>
        ({ ...day, content: await protect(day.content, childId) }))) }),
    journalArchive: () => send<JournalArchiveEntry[]>('/journal/archive'),
    journalText: (childId: string, range?: DateRange) =>
      send<string>('/children/' + id(childId) + '/journal/export' + journalQuery(range, true), 'GET', undefined, 'text'),
    journalOutput: (childId: string, range: DateRange) =>
      send<JournalOutput>('/children/' + id(childId) + '/journal/output' + journalQuery(range), 'POST'),
    journalWord: async (childId: string, range: DateRange, revision: string) => {
      const query = journalQuery(range);
      const data = await send<ArrayBuffer>('/children/' + id(childId) + '/journal/output/word' + query +
        (query ? '&' : '?') + 'revision=' + id(revision), 'POST', undefined, 'arrayBuffer', 150000);
      if (!roster) return data;
      const { restoreWordNames } = await import('../writing/wordNames');
      return restoreWordNames(data, names);
    },
    saveJournalEntry: (entryId: string, edit: Partial<JournalEdit>, expected_version: number) =>
      send<JournalEntry>('/journal-entries/' + id(entryId), 'PATCH', { ...edit, expected_version }),
    areaJournals: (range: { from: string; to: string }) =>
      send<AreaJournalOverview>('/area-journals' + journalQuery(range)),
    draftAreaJournal: async (childId: string, draft: AreaJournalDraftInput) =>
      send<Job>('/children/' + id(childId) + '/area-journals/draft' + privateQuery, 'POST', await protectAreaText(draft, childId)),
    autoDraftAreaJournal: (childId: string, input: AreaJournalAutoDraftInput) =>
      send<Job>('/children/' + id(childId) + '/area-journals/auto-draft' + privateQuery, 'POST', {
        date_from: input.range.from, date_to: input.range.to, ...(input.area ? { area: input.area } : {}),
        exclude_notice_ids: input.excludeNoticeIds ?? [], ...(input.force ? { force: true } : {}),
      }),
    createAreaJournal: async (childId: string, entry: AreaJournalInput) =>
      send<AreaJournalEntry>('/children/' + id(childId) + '/area-journals', 'POST', await protectAreaText(entry, childId)),
    saveAreaJournal: async (entry: Pick<AreaJournalEntry, 'entry_id' | 'child_id' | 'version'>, edit: Partial<AreaJournalInput>) =>
      send<AreaJournalEntry>('/area-journals/' + id(entry.entry_id), 'PATCH',
        { ...(await protectAreaText(edit, entry.child_id)), expected_version: entry.version }),
    deleteAreaJournal: (entryId: string) => send<void>('/area-journals/' + id(entryId), 'DELETE'),
    areaJournalText: (childId: string, range: { from: string; to: string }) =>
      send<string>('/children/' + id(childId) + '/area-journals/export' + journalQuery(range), 'GET', undefined, 'text'),
    areaJournalWord: async (childId: string, range: { from: string; to: string }) => {
      const data = await send<ArrayBuffer>('/children/' + id(childId) + '/area-journals/word' + journalQuery(range), 'POST',
        undefined, 'arrayBuffer', 150000);
      if (!roster) return data;
      const { restoreWordNames } = await import('../writing/wordNames');
      return restoreWordNames(data, names);
    },
  };
}

export type V2Api = ReturnType<typeof createV2Api>;
