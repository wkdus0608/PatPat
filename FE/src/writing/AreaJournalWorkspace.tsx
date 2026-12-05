// 분기 영역 관찰일지(2026-12-04 멘토 피드백): 분기마다 아이별로 표준보육과정 5영역을 한 건씩 채운다.
// 한 건은 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원. 메모로 초안을 만들고, 메모를 고쳐 다시 만들 수 있다.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { ApiError, errorMessage } from '../api/client';
import {
  OBSERVATION_AREAS, type Area, type AreaJournalChild, type AreaJournalEntry, type AreaJournalInput, type AreaJournalOverview,
  type V2Api,
} from '../api/v2';
import { DatePicker, todayDate } from '../ui/DatePicker';
import { colors } from '../ui/theme';
import { WorkButton, WorkChoice, WorkField, WorkMessage, useWorkAction, workStyles } from '../ui/WorkFields';
import {
  AREA_JOURNAL_PARTS, ageHint, ageLabel, changedFields, defaultObservedDate, emptyForm, formOf, isDirty, latestEntry,
  missingParts, progressText,
} from './areaJournal';
import { quarterLabel, quarterRange, shiftQuarter, type Range } from './journalRange';
import { JournalText } from './JournalWorkspace';
import { waitForJob } from './NoticeReview';

function AreaChip({ area, filled, disabled, onPress }: { area: Area; filled: boolean; disabled: boolean; onPress(): void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={area + (filled ? ' 작성함' : ' 비어 있음')}
      accessibilityState={{ disabled }} disabled={disabled} onPress={onPress}
      style={[workStyles.choice, filled && workStyles.choiceSelected, disabled && workStyles.disabled]}>
      <Text style={[workStyles.choiceText, filled && workStyles.choiceTextSelected]}>{(filled ? '✓ ' : '') + area}</Text>
    </Pressable>
  );
}

function AreaJournalEditor({ api, child, entry, area, range, onSaved, onDeleted, onConflict, onClose }: {
  api: V2Api; child: AreaJournalChild; entry: AreaJournalEntry | null; area: Area; range: Range;
  onSaved(entry: AreaJournalEntry): void; onDeleted(): void; onConflict(): void; onClose(): void;
}) {
  const [initial] = useState<AreaJournalInput>(() => entry ? formOf(entry) : emptyForm(area, defaultObservedDate(todayDate(), range)));
  const [form, setForm] = useState<AreaJournalInput>(initial);
  const [draftAge, setDraftAge] = useState<number | null | undefined>(undefined);
  const [confirm, setConfirm] = useState<'delete' | 'close' | null>(null);
  const drafting = useWorkAction();
  const saving = useWorkAction();
  const busy = drafting.busy || saving.busy;
  const hasParts = AREA_JOURNAL_PARTS.some(part => form[part.key].trim());
  const update = (change: Partial<AreaJournalInput>) => {
    setConfirm(null);
    setForm(current => ({ ...current, ...change }));
  };

  async function draft() {
    const job = await waitForJob(api, await api.draftAreaJournal(child.child_id, {
      area: form.area, observed_date: form.observed_date, memo: form.memo,
    }));
    const result = job.result ?? {};
    update({
      development: result.development ?? '', support: result.support ?? '', reaction: result.reaction ?? '', plan: result.plan ?? '',
    });
    setDraftAge(result.age_months ?? null);
  }

  async function save() {
    const missing = missingParts(form);
    if (missing.length) {
      saving.setError('비어 있는 칸을 채워 주세요: ' + missing.join(', '));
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
    <View style={workStyles.panel}>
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
        <WorkButton label={hasParts ? '메모로 다시 만들기' : '초안 만들기'} busy={drafting.busy}
          disabled={!form.memo.trim() || saving.busy} onPress={() => { void drafting.run(draft); }} />
      </View>
      {drafting.busy && <WorkMessage>초안을 만들고 있어요. 10~20초쯤 걸려요.</WorkMessage>}
      {hasParts && !drafting.busy && <WorkMessage>메모를 고친 뒤 다시 만들면 아래 네 칸이 새 초안으로 바뀌어요.</WorkMessage>}
      {draftAge !== undefined && !drafting.busy &&
        <WorkMessage>{draftAge == null ? '개월 수 없이 만든 초안이에요.' : draftAge + '개월 기준으로 만든 초안이에요.'} 고친 뒤 저장해 주세요.</WorkMessage>}
      {drafting.error && <WorkMessage error>{drafting.error}</WorkMessage>}
      {AREA_JOURNAL_PARTS.map(part => <WorkField key={part.key} label={part.label} value={form[part.key]} multiline
        maxLength={3000} editable={!busy} placeholder={part.placeholder} style={styles.part}
        onChangeText={value => update({ [part.key]: value } as Partial<AreaJournalInput>)} />)}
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

function AreaJournalCard({ child, areas, disabled, onOpen, onOutput, outputBusy }: {
  child: AreaJournalChild; areas: readonly Area[]; disabled: boolean; outputBusy: boolean;
  onOpen(area: Area): void; onOutput(): void;
}) {
  return (
    <View style={workStyles.panel}>
      <View style={workStyles.between}>
        <Text style={workStyles.title}>{child.name} · {ageLabel(child.age_months)}</Text>
        <Text style={workStyles.hint}>{child.filled_areas.length}/{areas.length} 영역</Text>
      </View>
      <View style={workStyles.row}>
        {areas.map(area => <AreaChip key={area} area={area} filled={child.filled_areas.includes(area)} disabled={disabled}
          onPress={() => onOpen(area)} />)}
      </View>
      {child.entries.length > 0 && <View style={[workStyles.row, styles.actions]}>
        <WorkButton label="글·Word로 출력" secondary busy={outputBusy} disabled={disabled} onPress={onOutput} />
      </View>}
    </View>
  );
}

export function AreaJournalWorkspace({ api, active, rosterVersion }: { api: V2Api; active: boolean; rosterVersion: number }) {
  const [range, setRange] = useState<Range>(() => quarterRange(todayDate()));
  const [overview, setOverview] = useState<AreaJournalOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [editing, setEditing] = useState<{ childId: string; area: Area; entryId: string | null } | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [output, setOutput] = useState<{ child: AreaJournalChild; text: string } | null>(null);
  const [outputChild, setOutputChild] = useState<string | null>(null);
  const outputAction = useWorkAction();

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
  function reloadAfter(observedDate: string, text: string) {
    setEditing(null);
    setMessage(text);
    if (observedDate < range.from || observedDate > range.to) changeRange(quarterRange(observedDate));
    else setAttempt(value => value + 1);
  }

  const areas = overview?.areas ?? OBSERVATION_AREAS;
  const editingChild = editing && overview?.children.find(child => child.child_id === editing.childId);
  const editingEntry = editing?.entryId ? editingChild?.entries.find(entry => entry.entry_id === editing.entryId) ?? null : null;

  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={workStyles.content}>
      <WorkMessage>분기마다 아이별로 5영역을 한 건씩 채워요. 한 건은 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원 순서예요.</WorkMessage>
      <View style={workStyles.between}>
        <WorkButton label="이전 분기" icon="chevron-back" secondary disabled={!!editing}
          onPress={() => changeRange(shiftQuarter(range.from, -1))} />
        <Text accessibilityRole="header" style={workStyles.title}>{quarterLabel(range)}</Text>
        <WorkButton label="다음 분기" icon="chevron-forward" secondary disabled={!!editing}
          onPress={() => changeRange(shiftQuarter(range.from, 1))} />
      </View>
      <View style={styles.dates}>
        <View style={styles.dateField}><DatePicker label="시작 날짜" value={range.from} max={range.to} disabled={!!editing}
          onChange={from => { if (from) changeRange({ ...range, from }); }} /></View>
        <View style={styles.dateField}><DatePicker label="종료 날짜" value={range.to} min={range.from} disabled={!!editing}
          onChange={to => { if (to) changeRange({ ...range, to }); }} /></View>
      </View>
      {message && <WorkMessage>{message}</WorkMessage>}
      {error && <>
        <WorkMessage error>{error}</WorkMessage>
        <WorkButton label="다시 불러오기" secondary onPress={() => setAttempt(value => value + 1)} />
      </>}
      {!overview && !error && <ActivityIndicator color={colors.ink} accessibilityLabel="분기 관찰일지 불러오는 중" />}
      {overview?.children.length === 0 && <WorkMessage>설정에서 아동을 등록해 주세요.</WorkMessage>}
      {!!overview?.children.length && !editing && <Text style={workStyles.hint}>{progressText(overview.children, areas.length)}</Text>}
      {editing && editingChild ? <AreaJournalEditor key={editing.childId + editing.area + (editing.entryId ?? '')} api={api}
        child={editingChild} entry={editingEntry} area={editing.area} range={range}
        onSaved={saved => reloadAfter(saved.observed_date, `${editingChild.name} · ${saved.area} 관찰일지를 저장했어요.`)}
        onDeleted={() => reloadAfter(range.from, `${editingChild.name} · ${editing.area} 관찰일지를 삭제했어요.`)}
        onConflict={() => {
          setEditing(null);
          setAttempt(value => value + 1);
        }}
        onClose={() => setEditing(null)} />
        : overview?.children.map(child => <AreaJournalCard key={child.child_id} child={child} areas={areas}
          disabled={outputAction.busy} outputBusy={outputAction.busy && outputChild === child.child_id}
          onOpen={area => {
            setMessage(null);
            setEditing({ childId: child.child_id, area, entryId: latestEntry(child, area)?.entry_id ?? null });
          }}
          onOutput={() => {
            setOutputChild(child.child_id);
            void outputAction.run(async () => setOutput({ child, text: await api.areaJournalText(child.child_id, range) }));
          }} />)}
      {outputAction.error && <WorkMessage error>{outputAction.error}</WorkMessage>}
      {output && <JournalText name={output.child.name} output={{ text: output.text, revision: '', can_export_word: true }}
        download={() => api.areaJournalWord(output.child.child_id, range)} onClose={() => setOutput(null)} />}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  dates: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  dateField: { flex: 1, minWidth: 115 },
  part: { minHeight: 96 },
  actions: { justifyContent: 'flex-end' },
});
