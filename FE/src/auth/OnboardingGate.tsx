import { useEffect, useState, type ReactNode } from 'react';
import { Ionicons } from '@expo/vector-icons';
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { errorMessage } from '../api/client';
import type { OnboardingStep, V2Api } from '../api/v2';
import { colors, layout, space } from '../ui/theme';
import { WorkButton, WorkMessage, useWorkAction, workStyles } from '../ui/WorkFields';
import type { Account } from './controller';
import { emptyRow, parseMonths, pastedRows, rosterProblem, type RosterRow } from './rosterRows';

function SetupFrame({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  return (
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={styles.page}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.scroll}>
        <View style={[styles.frame, { paddingTop: insets.top + 24, paddingBottom: insets.bottom + 24 }]}>{children}</View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

export function OnboardingGate({ account, api, children }: { account: Account; api: V2Api; children: ReactNode }) {
  const [step, setStep] = useState<OnboardingStep | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    setError(null);
    void api.onboarding().then(progress => {
      if (current) setStep(progress.step);
    }).catch(failure => { if (current) setError(errorMessage(failure)); });
    return () => { current = false; };
  }, [api, attempt]);

  if (step === 5) return children;
  if (step !== null) return <RosterSetup account={account} api={api} onDone={() => setStep(5)} />;
  return (
    <SetupFrame>
      <Text accessibilityRole="header" style={workStyles.heading}>첫 설정</Text>
      {error ? <>
        <WorkMessage error>{error}</WorkMessage>
        <WorkButton label="다시 시도" onPress={() => setAttempt(value => value + 1)} />
        <WorkButton label="로그아웃" secondary onPress={() => { void account.logout(); }} />
      </> : <ActivityIndicator color={colors.ink} accessibilityLabel="첫 설정 확인 중" />}
    </SetupFrame>
  );
}

/**
 * 첫 설정은 한 화면이다(2026-12-04 멘토 피드백: 설정이 길면 교사가 시작하기 전에 떠난다).
 * 아이 이름과 개월 수만 받는다. 반 이름·장소·시간·말투·특성은 설정 화면에서 필요한 교사만 넣는다.
 */
function RosterSetup({ account, api, onDone }: { account: Account; api: V2Api; onDone(): void }) {
  const [rows, setRows] = useState<RosterRow[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const action = useWorkAction();
  const token = account.session.token;
  const legacy = account.api;
  const unauthorized = account.unauthorized;

  useEffect(() => {
    let current = true;
    setLoadError(null);
    async function load(): Promise<RosterRow[]> {
      const children = await legacy.listChildren(token);
      if (!children.length) return [emptyRow(), emptyRow(), emptyRow()];
      const details = await Promise.all(children.map(child => api.childDetails(child.child_id)));
      return children.map((child, index) => {
        const months = details[index].age_months;
        const saved = months === null || months === undefined ? '' : String(months);
        return { key: child.child_id, childId: child.child_id, name: child.name, months: saved, savedMonths: saved };
      });
    }
    void load().then(value => { if (current) setRows(value); }).catch(error => {
      if (!current) return;
      unauthorized(error);
      setLoadError(errorMessage(error));
    });
    return () => { current = false; };
  }, [api, legacy, token, unauthorized, attempt]);

  function change(key: string, patch: Partial<RosterRow>) {
    setRows(items => items?.map(row => row.key === key ? { ...row, ...patch } : row) ?? null);
  }

  function changeName(row: RosterRow, text: string) {
    const pasted = pastedRows(text);
    if (!pasted) { change(row.key, { name: text }); return; }
    // 여러 줄을 붙여 넣으면 한 줄에 한 명씩 칸을 나눈다('하준 26'이면 개월 수도 채운다).
    // 한 명만 적고 줄을 바꾸면(엔터) 마지막 칸일 때 빈 칸을 하나 더 만든다.
    setRows(items => {
      if (!items) return items;
      const index = items.findIndex(item => item.key === row.key);
      const created = pasted.map(({ name, months }) => ({ ...emptyRow(), name, months }));
      const [first, ...rest] = created;
      const replaced = first ? { ...items[index], name: first.name, months: first.months || items[index].months }
        : { ...items[index], name: '' };
      const extra = rest.length === 0 && index === items.length - 1 ? [emptyRow()] : rest;
      return [...items.slice(0, index), replaced, ...extra, ...items.slice(index + 1)];
    });
  }

  async function save(current: RosterRow[]) {
    const problem = rosterProblem(current);
    if (problem) { action.setError(problem); return; }
    for (const row of current) {
      const months = parseMonths(row.months);
      if (row.childId) {
        if (row.months.trim() !== row.savedMonths) await api.saveChildDetails(row.childId, { age_months: months ?? null });
        continue;
      }
      const name = row.name.trim();
      if (!name) continue;
      const child = await legacy.createChild(token, name).catch(error => { unauthorized(error); throw error; });
      // 다음에 실패해도 같은 아이를 두 번 만들지 않게, 만든 아이는 바로 기존 아이로 바꿔 둔다.
      setRows(items => items?.map(item => item.key === row.key
        ? { ...item, childId: child.child_id, key: child.child_id } : item) ?? null);
      if (months !== null && months !== undefined) {
        await api.saveChildDetails(child.child_id, { age_months: months });
        setRows(items => items?.map(item => item.key === child.child_id ? { ...item, savedMonths: String(months) } : item) ?? null);
      }
    }
    await api.saveOnboarding(5);
    onDone();
  }

  return (
    <SetupFrame>
      <View style={workStyles.between}>
        <Text style={styles.brand}>PatPat</Text>
        <WorkButton label="로그아웃" secondary disabled={action.busy || account.busy}
          onPress={() => { void account.logout(); }} />
      </View>
      <Text style={workStyles.hint}>첫 설정</Text>
      <Text accessibilityRole="header" style={workStyles.heading}>우리 반 아이들</Text>
      <WorkMessage>아이 이름과 개월 수만 적으면 바로 시작할 수 있어요. 개월 수는 아이 나이에 맞는 글을 쓰는 데 써요.
        모르면 비워 두고 나중에 설정에서 넣어도 돼요.</WorkMessage>
      {loadError ? <>
        <WorkMessage error>{loadError}</WorkMessage>
        <WorkButton label="다시 시도" onPress={() => setAttempt(value => value + 1)} />
      </> : !rows ? <ActivityIndicator color={colors.ink} accessibilityLabel="명단 불러오는 중" /> : <>
        <View style={workStyles.panel}>
          <View style={styles.rowHeader}>
            <Text style={[workStyles.label, styles.nameColumn]}>이름</Text>
            <Text style={[workStyles.label, styles.monthsColumn]}>개월 수</Text>
            <View style={styles.removeColumn} />
          </View>
          {rows.map((row, index) => <View key={row.key} style={styles.row}>
            {row.childId
              ? <Text style={[workStyles.body, styles.nameColumn, styles.savedName]}>{row.name}</Text>
              : <TextInput accessibilityLabel={'아이 ' + (index + 1) + ' 이름'} value={row.name} maxLength={2000}
                placeholder={index === 0 ? '예: 하준' : '이름'} placeholderTextColor={colors.muted} editable={!action.busy}
                multiline numberOfLines={1} scrollEnabled={false} onChangeText={text => changeName(row, text)}
                style={[workStyles.input, styles.nameColumn, styles.nameInput]} />}
            <TextInput accessibilityLabel={(row.name.trim() || '아이 ' + (index + 1)) + ' 개월 수'} value={row.months}
              placeholder={index === 0 ? '예: 26' : '개월'} placeholderTextColor={colors.muted} keyboardType="number-pad"
              maxLength={5} editable={!action.busy} onChangeText={months => change(row.key, { months })}
              style={[workStyles.input, styles.monthsColumn]} />
            {row.childId ? <View style={styles.removeColumn} /> : <Pressable accessibilityRole="button"
              accessibilityLabel={'아이 ' + (index + 1) + ' 칸 지우기'} disabled={action.busy}
              onPress={() => setRows(items => items?.filter(item => item.key !== row.key) ?? null)}
              style={({ pressed }) => [styles.removeColumn, styles.remove, pressed && workStyles.pressed]}>
              <Ionicons name="close" size={20} color={colors.muted} />
            </Pressable>}
          </View>)}
          <WorkButton label="+ 아이 추가" secondary disabled={action.busy}
            onPress={() => setRows(items => [...(items ?? []), emptyRow()])} />
          <WorkMessage>여러 명을 한 번에 붙여 넣을 수도 있어요. 한 줄에 한 명씩 '하준 26'처럼 이름 뒤에 개월 수를 적어 주세요.</WorkMessage>
        </View>
        {action.error && <WorkMessage error>{action.error}</WorkMessage>}
        <WorkButton label="시작하기" busy={action.busy} disabled={account.busy}
          onPress={() => { void action.run(() => save(rows)); }} />
      </>}
    </SetupFrame>
  );
}

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: colors.background },
  scroll: { alignItems: 'center', flexGrow: 1 },
  frame: { maxWidth: layout.maxWidth, width: '100%', paddingHorizontal: layout.gutter, gap: space.lg },
  brand: { color: colors.ink, fontSize: 28, fontWeight: '900', letterSpacing: -1.2 },
  rowHeader: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  nameColumn: { flex: 1 },
  monthsColumn: { width: 88 },
  removeColumn: { width: 36 },
  remove: { height: layout.control, alignItems: 'center', justifyContent: 'center' },
  savedName: { paddingHorizontal: space.xs },
  // multiline only so a pasted list keeps its line breaks; it still looks like one line
  nameInput: { height: layout.control, textAlignVertical: 'center' },
});
