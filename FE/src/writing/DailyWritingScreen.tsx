import { forwardRef, useCallback, useEffect, useImperativeHandle, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import type { V2Api } from '../api/v2';
import type { Account } from '../auth/controller';
import { WorkChoice, workStyles } from '../ui/WorkFields';
import { AreaJournalWorkspace } from './AreaJournalWorkspace';
import { JournalWorkspace } from './JournalWorkspace';
import { NoticeWorkspace } from './NoticeWorkspace';
import type { WritingHandle } from './WritingScreen';

export const DailyWritingScreen = forwardRef<WritingHandle, {
  account: Account; api: V2Api; active: boolean; rosterVersion: number; onGoToRecording(): void;
}>(function DailyWritingScreen({ account, api, active, rosterVersion, onGoToRecording }, ref) {
  const [mode, setMode] = useState<'알림장' | '관찰일지'>('알림장');
  // 2026-12-04: 관찰일지는 분기 영역(5영역·4단계)이 기본이고, 예전 날짜별 기록은 옆에서 그대로 볼 수 있다.
  const [journalView, setJournalView] = useState<'분기 영역' | '날짜별 기록'>('분기 영역');
  const [journalVersion, setJournalVersion] = useState(0);
  const onJournalUpdated = useCallback(() => setJournalVersion(version => version + 1), []);
  useEffect(() => { if (active) setMode('알림장'); }, [active]);
  useImperativeHandle(ref, () => ({
    back() {
      if (mode === '관찰일지') setMode('알림장');
      else onGoToRecording();
    },
    async leave() { return true; },
  }), [mode, onGoToRecording]);

  return (
    <View style={styles.workspace}>
      <View style={styles.modes}>
        <Text style={workStyles.heading}>일지 작성</Text>
        <View accessibilityRole="radiogroup" accessibilityLabel="기록 유형" style={workStyles.row}>
          <WorkChoice label="알림장" selected={mode === '알림장'} onPress={() => setMode('알림장')} />
          <WorkChoice label="관찰일지" selected={mode === '관찰일지'} onPress={() => setMode('관찰일지')} />
        </View>
        {mode === '관찰일지' && <View accessibilityRole="radiogroup" accessibilityLabel="관찰일지 보기" style={workStyles.row}>
          <WorkChoice label="분기 영역" selected={journalView === '분기 영역'} onPress={() => setJournalView('분기 영역')} />
          <WorkChoice label="날짜별 기록" selected={journalView === '날짜별 기록'} onPress={() => setJournalView('날짜별 기록')} />
        </View>}
      </View>
      <View style={[styles.workspace, mode !== '알림장' && styles.hidden]}>
        <NoticeWorkspace account={account} api={api} active={active && mode === '알림장'} rosterVersion={rosterVersion}
          onJournalUpdated={onJournalUpdated} />
      </View>
      <View style={[styles.workspace, (mode !== '관찰일지' || journalView !== '분기 영역') && styles.hidden]}>
        <AreaJournalWorkspace api={api} active={active && mode === '관찰일지' && journalView === '분기 영역'}
          rosterVersion={rosterVersion} />
      </View>
      <View style={[styles.workspace, (mode !== '관찰일지' || journalView !== '날짜별 기록') && styles.hidden]}>
        <JournalWorkspace account={account} api={api} active={active && mode === '관찰일지' && journalView === '날짜별 기록'}
          rosterVersion={rosterVersion} journalVersion={journalVersion} />
      </View>
    </View>
  );
});

const styles = StyleSheet.create({
  workspace: { flex: 1 },
  hidden: { display: 'none' },
  modes: { paddingHorizontal: 22, paddingBottom: 6, gap: 9 },
});
