import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { errorMessage } from '../api/client';
import type { ChildDetails, Classroom, V2Api } from '../api/v2';
import { parseMonths } from '../auth/rosterRows';
import { DatePicker, todayDate } from '../ui/DatePicker';
import { colors } from '../ui/theme';
import { WorkButton, WorkChoice, WorkField, WorkMessage, useWorkAction, workStyles } from '../ui/WorkFields';

type Draft = { months: string; gender: string | null; birth_date: string | null };

function draftOf(details: ChildDetails): Draft {
  const months = details.age_months === null || details.age_months === undefined ? '' : String(details.age_months);
  return { months, gender: details.gender, birth_date: details.birth_date };
}

/**
 * 설정의 아동 화면: 개월 수(알림장·관찰일지를 나이에 맞게 쓰는 데 씀)와 성별·생년월일(관찰일지 Word 머리글).
 * 첫 설정에서는 이름과 개월 수만 받으므로(2026-12-04) 나머지는 필요한 교사만 여기서 넣는다.
 */
export function ChildAgeField({ api, childId, childName, disabled }: {
  api: V2Api; childId: string; childName: string; disabled?: boolean;
}) {
  const [saved, setSaved] = useState<Draft | null>(null);
  const [draft, setDraft] = useState<Draft>({ months: '', gender: null, birth_date: null });
  const [loadError, setLoadError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const action = useWorkAction();
  useEffect(() => {
    let current = true;
    setSaved(null);
    setLoadError(null);
    void api.childDetails(childId).then(details => {
      if (!current) return;
      setSaved(draftOf(details));
      setDraft(draftOf(details));
    }).catch(error => { if (current) setLoadError(errorMessage(error)); });
    return () => { current = false; };
  }, [api, childId]);

  const changed = !!saved && (draft.months.trim() !== saved.months || draft.gender !== saved.gender || draft.birth_date !== saved.birth_date);

  async function save() {
    if (!saved) return;
    const months = parseMonths(draft.months);
    if (months === undefined) {
      action.setError('개월 수는 0~120 사이 숫자로 적어 주세요. 모르면 비워 두세요.');
      return;
    }
    const patch: Partial<ChildDetails> = {};
    if (draft.months.trim() !== saved.months) patch.age_months = months;
    if (draft.gender !== saved.gender) patch.gender = draft.gender;
    if (draft.birth_date !== saved.birth_date) patch.birth_date = draft.birth_date;
    const details = await api.saveChildDetails(childId, patch);
    setSaved(draftOf(details));
    setDraft(draftOf(details));
    setDone(true);
  }

  function edit(change: Partial<Draft>) {
    setDraft(value => ({ ...value, ...change }));
    setDone(false);
  }

  const busy = disabled || action.busy;
  return <View style={workStyles.panel}>
    <Text style={workStyles.title}>개월 수</Text>
    <WorkMessage>알림장과 관찰일지를 아이 나이에 맞게 쓰는 데 써요. 날이 지나면 개월 수가 저절로 늘어나요.</WorkMessage>
    {loadError ? <WorkMessage error>{loadError}</WorkMessage> : !saved
      ? <ActivityIndicator color={colors.ink} accessibilityLabel="아동 정보 불러오는 중" /> : <>
        <WorkField label={childName + ' 개월 수'} value={draft.months} keyboardType="number-pad" maxLength={5}
          placeholder="예: 26" editable={!busy} onChangeText={months => edit({ months })} />
        <Text style={workStyles.title}>관찰일지 머리글 (선택)</Text>
        <Text style={workStyles.label}>성별</Text>
        <View accessibilityRole="radiogroup" accessibilityLabel={childName + ' 성별'} style={workStyles.row}>
          {(['남', '여'] as const).map(gender => <WorkChoice key={gender} label={gender} selected={draft.gender === gender}
            disabled={busy} onPress={() => edit({ gender: draft.gender === gender ? null : gender })} />)}
        </View>
        <DatePicker label={childName + ' 생년월일'} value={draft.birth_date} max={todayDate()} years disabled={busy}
          onChange={birth_date => edit({ birth_date })} />
        {action.error && <WorkMessage error>{action.error}</WorkMessage>}
        {done && <WorkMessage>저장했어요.</WorkMessage>}
        <WorkButton label="아동 정보 저장" secondary busy={action.busy} disabled={disabled || !changed}
          onPress={() => { void action.run(save); }} />
      </>}
  </View>;
}

/** 설정 첫 화면의 반 이름. 첫 설정에서 빼서(2026-12-04) 바꾸고 싶은 교사만 여기서 바꾼다. 기본은 '우리 반'. */
export function ClassroomNameField({ api, disabled }: { api: V2Api; disabled?: boolean }) {
  const [room, setRoom] = useState<Classroom | null>(null);
  const [name, setName] = useState('');
  const [loadError, setLoadError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const action = useWorkAction();
  useEffect(() => {
    let current = true;
    void api.classrooms().then(rooms => {
      if (!current || !rooms[0]) return;
      setRoom(rooms[0]);
      setName(rooms[0].name);
    }).catch(error => { if (current) setLoadError(errorMessage(error)); });
    return () => { current = false; };
  }, [api]);
  if (loadError) return <WorkMessage error>{loadError}</WorkMessage>;
  if (!room) return null;
  return <View style={workStyles.field}>
    <WorkField label="반 이름" value={name} maxLength={100} editable={!disabled && !action.busy}
      onChangeText={value => { setName(value); setDone(false); }} />
    {action.error && <WorkMessage error>{action.error}</WorkMessage>}
    {done && <WorkMessage>반 이름을 저장했어요.</WorkMessage>}
    {name.trim() !== room.name && <WorkButton label="반 이름 저장" secondary busy={action.busy}
      disabled={disabled || !name.trim()} onPress={() => { void action.run(async () => {
        const updated = await api.saveClassroom({ classroom_id: room.classroom_id, name: name.trim() });
        setRoom(updated);
        setName(updated.name);
        setDone(true);
      }); }} />}
  </View>;
}
