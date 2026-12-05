import { forwardRef, useCallback, useEffect, useImperativeHandle, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import type { V2Api } from '../api/v2';
import type { Account } from '../auth/controller';
import { WorkSegment, workStyles } from '../ui/WorkFields';
import { AreaJournalWorkspace } from './AreaJournalWorkspace';
import { JournalWorkspace } from './JournalWorkspace';
import { NoticeWorkspace } from './NoticeWorkspace';
import type { WritingHandle } from './WritingScreen';

// 2026-12-04: 관찰일지는 분기 영역(5영역·4단계)이 기본이고, 예전 날짜별 기록은 옆에서 그대로 볼 수 있다.
// 2026-12-05 사용자 요청으로 두 줄이던 갈래 버튼(알림장/관찰일지, 분기 영역/날짜별 기록)을 한 줄로 합쳤다.
// '관찰일지'는 분기 영역 관찰일지를 연다.
const views = ['알림장', '관찰일지', '날짜별 기록'] as const;
type WritingTab = typeof views[number];

export const DailyWritingScreen = forwardRef<WritingHandle, {
  account: Account; api: V2Api; active: boolean; rosterVersion: number; onGoToRecording(): void;
}>(function DailyWritingScreen({ account, api, active, rosterVersion, onGoToRecording }, ref) {
  const [view, setView] = useState<WritingTab>('알림장');
  const [journalVersion, setJournalVersion] = useState(0);
  const onJournalUpdated = useCallback(() => setJournalVersion(version => version + 1), []);
  useEffect(() => { if (active) setView('알림장'); }, [active]);
  useImperativeHandle(ref, () => ({
    back() {
      if (view !== '알림장') setView('알림장');
      else onGoToRecording();
    },
    async leave() { return true; },
  }), [view, onGoToRecording]);

  return (
    <View style={styles.workspace}>
      <View style={workStyles.pageHeader}>
        <Text accessibilityRole="header" style={workStyles.heading}>일지 작성</Text>
        <WorkSegment label="기록 유형" options={views} value={view} onChange={next => setView(next)} />
      </View>
      <View style={[styles.workspace, view !== '알림장' && styles.hidden]}>
        <NoticeWorkspace account={account} api={api} active={active && view === '알림장'} rosterVersion={rosterVersion}
          onJournalUpdated={onJournalUpdated} />
      </View>
      <View style={[styles.workspace, view !== '관찰일지' && styles.hidden]}>
        <AreaJournalWorkspace api={api} active={active && view === '관찰일지'} rosterVersion={rosterVersion} />
      </View>
      <View style={[styles.workspace, view !== '날짜별 기록' && styles.hidden]}>
        <JournalWorkspace account={account} api={api} active={active && view === '날짜별 기록'}
          rosterVersion={rosterVersion} journalVersion={journalVersion} />
      </View>
    </View>
  );
});

const styles = StyleSheet.create({
  workspace: { flex: 1 },
  hidden: { display: 'none' },
});
