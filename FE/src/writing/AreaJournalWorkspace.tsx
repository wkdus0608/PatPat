// 분기 영역 관찰일지(2026-12-04 멘토 피드백): 분기마다 아이별로 표준보육과정 5영역을 한 건씩 채운다.
// 한 건은 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원이 이어지는 한 단락이다(2026-12-05: 네 칸으로 나누지 않는다).
// 2026-12-08: 알림장에 그 영역으로 쓸 내용이 없으면 AI가 억지로 쓰지 않고 알려 주며, 직접 쓰거나 그래도 채워 쓰게 한다.
// 2026-12-07 사용자 요청: 영역·관찰일·메모를 고르는 화면이 너무 복잡해서, 아이마다 카드를 두고 '관찰일지 작성하기' 한 번이면
// 확정한 알림장에서 아직 안 쓴 영역을 채울 내용을 AI가 골라 쓴다. 쓴 영역은 눌러도 되지 않게 막고, 영역을 누르면 그 영역으로 좁힌다.
// 메모로 직접 쓰는 길은 맨 아래 '수동으로 작성하기'로 남는다.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { ApiError, errorMessage } from '../api/client';
import {
  OBSERVATION_AREAS, type Area, type AreaJournalChild, type AreaJournalEntry, type AreaJournalInput, type AreaJournalOverview,
  type V2Api,
} from '../api/v2';
import { DatePicker, todayDate } from '../ui/DatePicker';
import { colors, space } from '../ui/theme';
import { WorkButton, WorkChoice, WorkField, WorkMessage, useWorkAction, workStyles } from '../ui/WorkFields';
import {
  AREA_JOURNAL_FLOW, FORCED_DRAFT_NOTE, NO_OTHER_FIT, ageHint, ageLabel, autoBlockedReason, autoDraftOf, autoHint, changedFields,
  defaultObservedDate, emptyForm, firstEmptyArea, formOf, hasContent, isDirty, noFitAreas, noFitMessage, progressText,
  remainingAreas, shortDate, snippet, writtenEntries, type AutoDraft,
} from './areaJournal';
import { quarterLabel, quarterRange, shiftQuarter, type Range } from './journalRange';
import { JournalText } from './JournalWorkspace';
import { waitForJob } from './NoticeReview';

type ChipState = 'filled' | 'chosen' | 'open';

// 쓴 영역(✓)은 눌러도 되지 않게 흐리게 막고, 아직 안 쓴 영역은 눌러 그 영역으로 좁힐 수 있다.
function AreaChip({ area, state, disabled, onPress }: { area: Area; state: ChipState; disabled: boolean; onPress(): void }) {
  const label = area + (state === 'filled' ? ' 작성함' : state === 'chosen' ? ' 선택됨' : ' 비어 있음');
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} aria-pressed={state === 'chosen'}
      accessibilityState={{ disabled: disabled || state === 'filled', selected: state === 'chosen' }}
      disabled={disabled || state === 'filled'} onPress={onPress}
      style={[workStyles.choice, state === 'filled' && styles.chipFilled, state === 'chosen' && styles.chipChosen, disabled && workStyles.disabled]}>
      <Text style={[workStyles.choiceText, state === 'filled' && workStyles.choiceTextSelected, state === 'chosen' && styles.chipChosenText]}>
        {(state === 'filled' ? '✓ ' : '') + area}
      </Text>
    </Pressable>
  );
}

// 글을 직접 쓰는 편집기: 이미 쓴 관찰일지를 고칠 때와 '수동으로 작성하기'에서 쓴다. 메모로 초안을 만들 수도 있다.
function AreaJournalEditor({ api, child, entry, area, range, embedded, onSaved, onDeleted, onConflict, onClose }: {
  api: V2Api; child: AreaJournalChild; entry: AreaJournalEntry | null; area: Area; range: Range; embedded?: boolean;
  onSaved(entry: AreaJournalEntry): void; onDeleted(): void; onConflict(): void; onClose(): void;
}) {
  const [initial] = useState<AreaJournalInput>(() => entry ? formOf(entry) : emptyForm(area, defaultObservedDate(todayDate(), range)));
  const [form, setForm] = useState<AreaJournalInput>(initial);
  const [draftAge, setDraftAge] = useState<number | null | undefined>(undefined);
  const [confirm, setConfirm] = useState<'delete' | 'close' | null>(null);
  const drafting = useWorkAction();
  const saving = useWorkAction();
  const busy = drafting.busy || saving.busy;
  const written = hasContent(form);
  const update = (change: Partial<AreaJournalInput>) => {
    setConfirm(null);
    setForm(current => ({ ...current, ...change }));
  };

  async function draft() {
    const job = await waitForJob(api, await api.draftAreaJournal(child.child_id, {
      area: form.area, observed_date: form.observed_date, memo: form.memo,
    }));
    const result = job.result ?? {};
    update({ content: result.content ?? '' });
    setDraftAge(result.age_months ?? null);
  }

  async function save() {
    if (!hasContent(form)) {
      saving.setError('관찰일지 내용을 채워 주세요. 초안을 만들거나 직접 써도 돼요.');
      return;
    }
    try {
      onSaved(entry ? await api.saveAreaJournal(entry, changedFields(entry, form)) : await api.createAreaJournal(child.child_id, form));
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === 'VERSION_CONFLICT') onConflict();
      throw failure;
    }
  }

  async function remove() {
    if (!entry) return;
    if (confirm !== 'delete') {
      setConfirm('delete');
      return;
    }
    await api.deleteAreaJournal(entry.entry_id);
    onDeleted();
  }

  function close() {
    if (isDirty(initial, form) && confirm !== 'close') {
      setConfirm('close');
      return;
    }
    onClose();
  }

  return (
    <View style={embedded ? styles.embedded : workStyles.panel}>
      <Text style={workStyles.title}>{child.name} · {ageLabel(child.age_months)} · {entry ? '관찰일지 수정' : '새 관찰일지'}</Text>
      <Text style={workStyles.label}>관찰영역</Text>
      <View accessibilityRole="radiogroup" accessibilityLabel="관찰영역" style={workStyles.row}>
        {OBSERVATION_AREAS.map(item => <WorkChoice key={item} label={item} selected={form.area === item} disabled={busy}
          onPress={() => update({ area: item })} />)}
      </View>
      <DatePicker label="관찰일" value={form.observed_date} disabled={busy}
        onChange={value => { if (value) update({ observed_date: value }); }} />
      <WorkField label="관찰 메모" value={form.memo} multiline maxLength={5000} editable={!busy}
        placeholder="활동 이름만 적어도 돼요. 예: 볼링 놀이, 공 굴려서 핀 쓰러뜨림, 좋아함"
        onChangeText={memo => update({ memo })} />
      <WorkMessage>{ageHint(child.age_months)}</WorkMessage>
      <View style={workStyles.row}>
        <WorkButton label={written ? '메모로 다시 만들기' : '초안 만들기'} busy={drafting.busy}
          disabled={!form.memo.trim() || saving.busy} onPress={() => { void drafting.run(draft); }} />
      </View>
      {drafting.busy && <WorkMessage>초안을 만들고 있어요. 10~20초쯤 걸려요.</WorkMessage>}
      {written && !drafting.busy && <WorkMessage>메모를 고친 뒤 다시 만들면 아래 관찰일지가 새 초안으로 바뀌어요.</WorkMessage>}
      {draftAge !== undefined && !drafting.busy &&
        <WorkMessage>{draftAge == null ? '개월 수 없이 만든 초안이에요.' : draftAge + '개월 기준으로 만든 초안이에요.'} 고친 뒤 저장해 주세요.</WorkMessage>}
      {drafting.error && <WorkMessage error>{drafting.error}</WorkMessage>}
      <WorkField label="관찰일지" value={form.content} multiline maxLength={6000} editable={!busy}
        placeholder={AREA_JOURNAL_FLOW + '이 이어지는 한 단락'} style={styles.paragraph}
        onChangeText={content => update({ content })} />
      {confirm === 'delete' && <WorkMessage error>삭제하면 되돌릴 수 없어요. 한 번 더 누르면 삭제돼요.</WorkMessage>}
      {confirm === 'close' && <WorkMessage error>저장하지 않은 내용이 있어요. 한 번 더 누르면 저장하지 않고 닫혀요.</WorkMessage>}
      {saving.error && <WorkMessage error>{saving.error}</WorkMessage>}
      <View style={[workStyles.row, styles.actions]}>
        {entry && <WorkButton label={confirm === 'delete' ? '정말 삭제' : '삭제'} secondary disabled={busy}
          onPress={() => { void saving.run(remove); }} />}
        <WorkButton label={confirm === 'close' ? '그래도 닫기' : '닫기'} secondary disabled={busy} onPress={close} />
        <WorkButton label="저장" busy={saving.busy} disabled={drafting.busy} onPress={() => { void saving.run(save); }} />
      </View>
    </View>
  );
}

// 알림장에서 골라 쓴 초안: 어느 영역을 어느 날 알림장에서 가져왔는지와 근거 문장을 보여 주고, 글만 고쳐 저장한다.
function AutoDraftPanel({ draft, forced, note, regenerating, error, onRegenerate, onSave, onClose }: {
  draft: AutoDraft; forced: boolean; note?: string; regenerating: boolean; error: string | null;
  onRegenerate(): void; onSave(form: AreaJournalInput): Promise<void>; onClose(): void;
}) {
  const [content, setContent] = useState(draft.form.content);
  const [confirmClose, setConfirmClose] = useState(false);
  const saving = useWorkAction();
  const busy = regenerating || saving.busy;
  const dirty = content !== draft.form.content;

  async function save() {
    if (!content.trim()) {
      saving.setError('관찰일지 내용을 채워 주세요.');
      return;
    }
    await onSave({ ...draft.form, content });
  }

  function close() {
    if (dirty && !confirmClose) {
      setConfirmClose(true);
      return;
    }
    onClose();
  }

  return (
    <View style={styles.sub}>
      <Text style={workStyles.label}>{draft.form.area} · {shortDate(draft.form.observed_date)} 알림장에서 가져왔어요</Text>
      {!!draft.form.memo && <Text style={styles.evidence}>“{draft.form.memo}”</Text>}
      {forced && <WorkMessage error>{FORCED_DRAFT_NOTE}</WorkMessage>}
      <WorkField label="관찰일지" value={content} multiline maxLength={6000} editable={!busy}
        placeholder={AREA_JOURNAL_FLOW + '이 이어지는 한 단락'} style={styles.paragraph}
        onChangeText={value => { setConfirmClose(false); setContent(value); }} />
      <WorkMessage>
        {draft.ageMonths == null ? '개월 수 없이 만든 초안이에요.' : draft.ageMonths + '개월 기준으로 만든 초안이에요.'} 고친 뒤 저장해 주세요.
      </WorkMessage>
      {regenerating && <WorkMessage>다른 알림장 내용으로 다시 만들고 있어요. 10~20초쯤 걸려요.</WorkMessage>}
      {note && !regenerating && <WorkMessage>{note}</WorkMessage>}
      {confirmClose && <WorkMessage error>고친 내용이 있어요. 한 번 더 누르면 저장하지 않고 닫혀요.</WorkMessage>}
      {(error || saving.error) && <WorkMessage error>{error ?? saving.error}</WorkMessage>}
      <View style={[workStyles.row, styles.actions]}>
        <WorkButton label="다른 내용으로 다시" secondary busy={regenerating} disabled={saving.busy} onPress={onRegenerate} />
        <WorkButton label={confirmClose ? '그래도 닫기' : '닫기'} secondary disabled={busy} onPress={close} />
        <WorkButton label="저장" busy={saving.busy} disabled={regenerating} onPress={() => { void saving.run(save); }} />
      </View>
    </View>
  );
}

// 알림장에 맞는 내용이 없을 때: 억지로 쓰지 않고, 직접 쓸지 그래도 채워 쓸지 고르게 한다.
function NoFitPanel({ areas, busy, error, onManual, onForce, onClose }: {
  areas: readonly Area[]; busy: boolean; error: string | null; onManual(): void; onForce(): void; onClose(): void;
}) {
  return (
    <View style={styles.sub}>
      <WorkMessage>{noFitMessage(areas)}</WorkMessage>
      {busy && <WorkMessage>가장 가까운 알림장으로 채워 쓰고 있어요.</WorkMessage>}
      {error && <WorkMessage error>{error}</WorkMessage>}
      <View style={[workStyles.row, styles.actions]}>
        <WorkButton label="닫기" secondary disabled={busy} onPress={onClose} />
        <WorkButton label="그래도 채워 쓰기" secondary busy={busy} onPress={onForce} />
        <WorkButton label="직접 쓰기" disabled={busy} onPress={onManual} />
      </View>
    </View>
  );
}

type CardPanel =
  | { kind: 'auto'; draft: AutoDraft; used: string[]; forced: boolean; note?: string }
  | { kind: 'none'; areas: Area[]; used: string[] }
  | { kind: 'manual'; area: Area }
  | { kind: 'edit'; entryId: string };

// 아이 한 명의 카드: 영역 칩(쓴 영역은 막힘), 적은 관찰일지, '관찰일지 작성하기'. 초안과 수정은 카드 안에서 열린다.
function AreaChildCard({ api, child, areas, range, outputBusy, outputDisabled, onOutput, onPanel, onSaved, onReload }: {
  api: V2Api; child: AreaJournalChild; areas: readonly Area[]; range: Range; outputBusy: boolean; outputDisabled: boolean;
  onOutput(): void; onPanel(childId: string, open: boolean): void; onSaved(observedDate: string, text: string): void; onReload(): void;
}) {
  const [chosen, setChosen] = useState<Area | null>(null);
  const [panel, setPanel] = useState<CardPanel | null>(null);
  const writing = useWorkAction();
  const remaining = remainingAreas(child, areas);
  const area = chosen && remaining.includes(chosen) ? chosen : null;
  const blocked = autoBlockedReason(child, remaining);
  const entries = writtenEntries(child, areas);
  const editing = panel?.kind === 'edit' ? child.entries.find(entry => entry.entry_id === panel.entryId) ?? null : null;
  const open = panel !== null || writing.busy;

  useEffect(() => {
    onPanel(child.child_id, open);
    return () => onPanel(child.child_id, false);
  }, [child.child_id, onPanel, open]);

  async function write(used: string[], force = false) {
    setPanel(current => current?.kind === 'auto' ? { ...current, note: undefined } : current);
    const job = await waitForJob(api, await api.autoDraftAreaJournal(child.child_id,
      { range, area: area ?? undefined, excludeNoticeIds: used, force }));
    const missing = noFitAreas(job.result);
    if (missing) {
      // '다른 내용으로 다시'에서 없다고 하면 보던 초안은 남긴다.
      setPanel(current => current?.kind === 'auto' ? { ...current, note: NO_OTHER_FIT } : { kind: 'none', areas: missing, used });
      return;
    }
    const draft = autoDraftOf(job.result);
    if (!draft) throw new ApiError(0, 'AI_BAD_OUTPUT', '글을 만드는 중 문제가 생겼어요. 다시 시도해 주세요.');
    setPanel({ kind: 'auto', draft, forced: force, used: draft.sourceNoticeId ? [...used, draft.sourceNoticeId] : used });
  }

  function closePanel() {
    setPanel(null);
    writing.setError(null);
  }

  async function saveDraft(form: AreaJournalInput) {
    const saved = await api.createAreaJournal(child.child_id, form);
    setPanel(null);
    setChosen(null);
    onSaved(saved.observed_date, `${child.name} · ${saved.area} 관찰일지를 저장했어요.`);
  }

  return (
    <View style={workStyles.panel}>
      {/* 출력 버튼은 따로 한 줄을 차지하지 않게 제목 줄 오른쪽에 둔다. */}
      <View style={workStyles.between}>
        <View style={styles.cardTitle}>
          <Text style={workStyles.title}>{child.name} · {ageLabel(child.age_months)}</Text>
          <Text style={workStyles.hint}>{child.filled_areas.length}/{areas.length} 영역 · 확정한 알림장 {child.notice_count}건</Text>
        </View>
        {child.entries.length > 0 &&
          <WorkButton label="글·Word로 출력" secondary busy={outputBusy} disabled={outputDisabled} onPress={onOutput} />}
      </View>
      <View accessibilityLabel={`${child.name} 관찰 영역`} style={workStyles.row}>
        {areas.map(item => <AreaChip key={item} area={item} disabled={open}
          state={child.filled_areas.includes(item) ? 'filled' : item === area ? 'chosen' : 'open'}
          onPress={() => setChosen(current => current === item ? null : item)} />)}
      </View>
      {(blocked ?? autoHint(area)) && <WorkMessage>{blocked ?? autoHint(area)}</WorkMessage>}
      <View style={workStyles.row}>
        <WorkButton label="관찰일지 작성하기" busy={writing.busy} disabled={!!blocked || panel !== null}
          onPress={() => { void writing.run(() => write([])); }} />
      </View>
      {writing.busy && panel === null && <WorkMessage>알림장에서 내용을 골라 쓰고 있어요. 10~20초쯤 걸려요.</WorkMessage>}
      {writing.error && panel === null && <WorkMessage error>{writing.error}</WorkMessage>}
      {entries.length > 0 && (
        <View style={styles.sub}>
          <Text style={workStyles.label}>적은 관찰일지</Text>
          {entries.map(entry => (
            <Pressable key={entry.entry_id} accessibilityRole="button" accessibilityLabel={`${entry.area} 관찰일지 수정`}
              accessibilityState={{ disabled: open }} disabled={open} onPress={() => setPanel({ kind: 'edit', entryId: entry.entry_id })}
              style={({ pressed }) => [styles.entryRow, open && workStyles.disabled, pressed && workStyles.pressed]}>
              <Text style={styles.entryArea}>{entry.area} · {shortDate(entry.observed_date)}</Text>
              <Text numberOfLines={2} style={workStyles.hint}>{snippet(entry.content)}</Text>
            </Pressable>
          ))}
        </View>
      )}
      {panel?.kind === 'auto' && <AutoDraftPanel key={panel.used.join(',')} draft={panel.draft} forced={panel.forced}
        note={panel.note} regenerating={writing.busy} error={writing.error}
        onRegenerate={() => { void writing.run(() => write(panel.used, panel.forced)); }} onSave={saveDraft} onClose={closePanel} />}
      {panel?.kind === 'none' && <NoFitPanel areas={panel.areas} busy={writing.busy} error={writing.error}
        onManual={() => { writing.setError(null); setPanel({ kind: 'manual', area: panel.areas[0] }); }}
        onForce={() => { void writing.run(() => write(panel.used, true)); }} onClose={closePanel} />}
      {panel?.kind === 'manual' && <AreaJournalEditor embedded api={api} child={child} entry={null} area={panel.area} range={range}
        onSaved={saved => { setPanel(null); setChosen(null); onSaved(saved.observed_date, `${child.name} · ${saved.area} 관찰일지를 저장했어요.`); }}
        onDeleted={closePanel} onConflict={() => { closePanel(); onReload(); }} onClose={closePanel} />}
      {panel?.kind === 'edit' && editing && <AreaJournalEditor key={editing.entry_id} embedded api={api} child={child} entry={editing}
        area={editing.area} range={range}
        onSaved={saved => { setPanel(null); onSaved(saved.observed_date, `${child.name} · ${saved.area} 관찰일지를 저장했어요.`); }}
        onDeleted={() => { setPanel(null); onSaved(range.from, `${child.name} · ${editing.area} 관찰일지를 삭제했어요.`); }}
        onConflict={() => { setPanel(null); onReload(); }} onClose={() => setPanel(null)} />}
    </View>
  );
}

// 맨 아래 '수동으로 작성하기': 알림장에서 가져오지 않고 영역·관찰일·메모를 직접 정해 쓴다.
function ManualAreaJournal({ api, roster, areas, range, onPanel, onSaved, onReload }: {
  api: V2Api; roster: AreaJournalChild[]; areas: readonly Area[]; range: Range;
  onPanel(childId: string, open: boolean): void; onSaved(observedDate: string, text: string): void; onReload(): void;
}) {
  const [childId, setChildId] = useState<string | null>(null);
  const child = roster.find(item => item.child_id === childId) ?? null;

  useEffect(() => {
    onPanel('manual', child !== null);
    return () => onPanel('manual', false);
  }, [child, onPanel]);

  return (
    <View style={workStyles.panel}>
      <Text style={workStyles.title}>수동으로 작성하기</Text>
      <WorkMessage>알림장에서 가져오지 않고 직접 써요. 아이를 고른 뒤 영역과 관찰일을 정하고, 메모로 초안을 만들거나 글을 바로 써 넣어요.</WorkMessage>
      <View accessibilityRole="radiogroup" accessibilityLabel="수동으로 작성할 아이" style={workStyles.row}>
        {roster.map(item => <WorkChoice key={item.child_id} label={item.name} selected={item.child_id === childId}
          onPress={() => setChildId(current => current === item.child_id ? null : item.child_id)} />)}
      </View>
      {child && <AreaJournalEditor key={child.child_id} embedded api={api} child={child} entry={null}
        area={firstEmptyArea(child, areas)} range={range}
        onSaved={saved => { setChildId(null); onSaved(saved.observed_date, `${child.name} · ${saved.area} 관찰일지를 저장했어요.`); }}
        onDeleted={() => setChildId(null)} onConflict={onReload} onClose={() => setChildId(null)} />}
    </View>
  );
}

export function AreaJournalWorkspace({ api, active, rosterVersion }: { api: V2Api; active: boolean; rosterVersion: number }) {
  const [range, setRange] = useState<Range>(() => quarterRange(todayDate()));
  const [overview, setOverview] = useState<AreaJournalOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [openPanels, setOpenPanels] = useState<ReadonlySet<string>>(new Set());
  const [output, setOutput] = useState<{ child: AreaJournalChild; text: string } | null>(null);
  const [outputChild, setOutputChild] = useState<string | null>(null);
  const outputAction = useWorkAction();
  const locked = openPanels.size > 0;

  const setPanelOpen = useCallback((key: string, open: boolean) => {
    setOpenPanels(current => {
      if (current.has(key) === open) return current;
      const next = new Set(current);
      if (open) next.add(key);
      else next.delete(key);
      return next;
    });
  }, []);

  useEffect(() => {
    if (!active) return;
    let current = true;
    setError(null);
    api.areaJournals(range).then(value => {
      if (current) setOverview(value);
    }).catch(failure => {
      if (current) setError(errorMessage(failure));
    });
    return () => { current = false; };
  }, [active, api, range, rosterVersion, attempt]);

  function changeRange(next: Range) {
    if (next.from === range.from && next.to === range.to) return;
    setOverview(null);
    setMessage(null);
    setRange(next);
  }
  const reload = useCallback(() => setAttempt(value => value + 1), []);
  function reloadAfter(observedDate: string, text: string) {
    setMessage(text);
    if (observedDate < range.from || observedDate > range.to) changeRange(quarterRange(observedDate));
    else reload();
  }

  const areas = overview?.areas ?? OBSERVATION_AREAS;

  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={workStyles.content}>
      <View style={workStyles.stepper}>
        <WorkButton label="이전 분기" icon="chevron-back" secondary disabled={locked}
          onPress={() => changeRange(shiftQuarter(range.from, -1))} />
        <Text accessibilityRole="header" style={[workStyles.title, workStyles.stepperLabel]}>{quarterLabel(range)}</Text>
        <WorkButton label="다음 분기" icon="chevron-forward" secondary disabled={locked}
          onPress={() => changeRange(shiftQuarter(range.from, 1))} />
      </View>
      <View style={styles.dates}>
        <View style={styles.dateField}><DatePicker label="시작 날짜" value={range.from} max={range.to} disabled={locked}
          onChange={from => { if (from) changeRange({ ...range, from }); }} /></View>
        <View style={styles.dateField}><DatePicker label="종료 날짜" value={range.to} min={range.from} disabled={locked}
          onChange={to => { if (to) changeRange({ ...range, to }); }} /></View>
      </View>
      <WorkMessage>
        아이마다 '관찰일지 작성하기'를 누르면 확정한 알림장에서 아직 안 쓴 영역을 채울 내용을 AI가 골라 써 줘요. 영역을 누르면 그 영역으로 좁히고, 맞는 내용이 없으면 알려 줘요.
        한 건은 {AREA_JOURNAL_FLOW}이 이어지는 한 단락이에요.
      </WorkMessage>
      {message && <WorkMessage>{message}</WorkMessage>}
      {error && <>
        <WorkMessage error>{error}</WorkMessage>
        <WorkButton label="다시 불러오기" secondary onPress={reload} />
      </>}
      {!overview && !error && <ActivityIndicator color={colors.ink} accessibilityLabel="분기 관찰일지 불러오는 중" />}
      {overview?.children.length === 0 && <WorkMessage>설정에서 아동을 등록해 주세요.</WorkMessage>}
      {!!overview?.children.length && <Text style={workStyles.hint}>{progressText(overview.children, areas.length)}</Text>}
      {overview?.children.map(child => <AreaChildCard key={child.child_id} api={api} child={child} areas={areas} range={range}
        outputDisabled={outputAction.busy} outputBusy={outputAction.busy && outputChild === child.child_id}
        onPanel={setPanelOpen} onSaved={reloadAfter} onReload={reload}
        onOutput={() => {
          setOutputChild(child.child_id);
          void outputAction.run(async () => setOutput({ child, text: await api.areaJournalText(child.child_id, range) }));
        }} />)}
      {outputAction.error && <WorkMessage error>{outputAction.error}</WorkMessage>}
      {output && <JournalText name={output.child.name} output={{ text: output.text, revision: '', can_export_word: true }}
        download={() => api.areaJournalWord(output.child.child_id, range)} onClose={() => setOutput(null)} />}
      {!!overview?.children.length && <ManualAreaJournal api={api} roster={overview.children} areas={areas} range={range}
        onPanel={setPanelOpen} onSaved={reloadAfter} onReload={reload} />}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  dates: { flexDirection: 'row', flexWrap: 'wrap', gap: space.md },
  dateField: { flex: 1, minWidth: 115 },
  paragraph: { minHeight: 220 },
  cardTitle: { flexShrink: 1 },
  actions: { justifyContent: 'flex-end' },
  // 카드 안에서 한 덩어리를 가르는 줄(상자 속 상자가 되지 않게 테두리 대신 윗줄만 둔다)
  sub: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.md, gap: space.sm },
  embedded: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space.md, gap: space.md },
  chipFilled: { backgroundColor: colors.green, borderColor: colors.greenInk, opacity: 0.6 }, // 쓴 영역: 눌러도 되지 않는 흐린 ✓
  chipChosen: { backgroundColor: colors.yellow, borderColor: colors.ink },
  chipChosenText: { fontWeight: '700' },
  evidence: { color: colors.muted, fontSize: 13, lineHeight: 19, backgroundColor: colors.surfaceMuted, borderRadius: 8, padding: space.md },
  entryRow: { gap: 2, paddingVertical: space.xs },
  entryArea: { color: colors.ink, fontSize: 14, lineHeight: 20, fontWeight: '700' },
});
