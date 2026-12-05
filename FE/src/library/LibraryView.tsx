import { Ionicons } from '@expo/vector-icons';
import { useMemo, useRef, type ComponentProps } from 'react';
import {
  ActivityIndicator,
  FlatList,
  Modal,
  Pressable,
  ScrollView,
  SectionList,
  StyleSheet,
  Text,
  View,
  type DimensionValue,
} from 'react-native';

import { recordingLabel } from '../recording/files';
import type { SavedRecording } from '../recording/storage';
import { colors, font, layout, radius, space } from '../ui/theme';
import { workStyles } from '../ui/WorkFields';
import { JournalArchive } from './JournalArchive';
import { playbackTime } from './playbackTime';
import type { JournalListItem, LibraryViewProps } from './types';

type IconName = ComponentProps<typeof Ionicons>['name'];
type RecordingSection = { title: string; data: SavedRecording[] };
const emptyRecordings: readonly SavedRecording[] = [];

function dateText(dateKey: string) {
  const parts = dateKey.split('-');
  return parts.length === 3
    ? parts[0] + '년 ' + Number(parts[1]) + '월 ' + Number(parts[2]) + '일'
    : dateKey;
}

function journalTitle(journal: JournalListItem) {
  return journal.title || (journal.childLabel || journal.childId) + ' 관찰일지';
}

function Button({
  label, onPress, icon, disabled = false, secondary = false, danger = false, busy = false, testID,
}: {
  label: string;
  onPress(): void;
  icon?: IconName;
  disabled?: boolean;
  secondary?: boolean;
  danger?: boolean;
  busy?: boolean;
  testID?: string;
}) {
  const ink = danger ? colors.white : colors.ink;
  return (
    <Pressable
      accessibilityRole="button" accessibilityLabel={label}
      accessibilityState={{ disabled, busy }} disabled={disabled} onPress={onPress}
      testID={testID}
      style={({ pressed }) => [
        workStyles.button, styles.shrink, secondary && workStyles.secondary, danger && styles.dangerButton,
        disabled && workStyles.disabled, pressed && !disabled && workStyles.pressed,
      ]}
    >
      {busy ? <ActivityIndicator size="small" color={ink} />
        : icon ? <Ionicons name={icon} size={19} color={ink} /> : null}
      <Text style={[workStyles.buttonText, styles.shrink, { color: ink }]}>{label}</Text>
    </Pressable>
  );
}

function Header({
  title, subtitle, onBack, onRefresh, busy = false,
}: {
  title: string;
  subtitle?: string;
  onBack?: () => void;
  onRefresh?: () => void;
  busy?: boolean;
}) {
  return (
    <View style={styles.header}>
      {(onBack || onRefresh) && (
        <View style={styles.navigationRow}>
          {onBack ? (
            <Pressable accessibilityRole="button" accessibilityLabel="이전 화면으로 돌아가기"
              accessibilityState={{ disabled: busy }} disabled={busy} onPress={onBack}
              style={({ pressed }) => [styles.backButton, busy && styles.disabledOpacity, pressed && styles.pressed]}
              testID="library-back"
            >
              <Ionicons name="chevron-back" size={19} color={colors.ink} />
              <Text style={styles.backLabel}>뒤로</Text>
            </Pressable>
          ) : <View />}
          {onRefresh && (
            <Pressable accessibilityRole="button" accessibilityLabel="목록 새로고침"
              accessibilityState={{ disabled: busy }} disabled={busy} onPress={onRefresh}
              style={({ pressed }) => [styles.iconButton, { flexDirection: 'row', gap: 5, minWidth: 105 }, busy && styles.disabledOpacity, pressed && styles.pressed]}
              testID="library-refresh"
            >
              {busy ? <ActivityIndicator size="small" color={colors.muted} /> : <Ionicons name="refresh-outline" size={19} color={colors.muted} />}
              <Text style={styles.backLabel}>새로고침</Text>
            </Pressable>
          )}
        </View>
      )}
      <Text accessibilityRole="header" style={workStyles.heading}>{title}</Text>
      {subtitle && <Text style={[workStyles.hint, styles.subtitle]}>{subtitle}</Text>}
    </View>
  );
}

function Notice({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={[workStyles.notice, styles.notice]} testID="library-notice">
      <Ionicons name="information-circle-outline" size={18} color={colors.ink} />
      <Text style={workStyles.noticeText}>{message}</Text>
    </View>
  );
}

function StatePanel({
  icon, title, message, loading = false, action,
}: {
  icon: IconName;
  title: string;
  message: string;
  loading?: boolean;
  action?: { label: string; onPress(): void; disabled?: boolean };
}) {
  return (
    <View style={styles.stateCard}>
      <View style={styles.stateIcon}>
        {loading ? <ActivityIndicator size="large" color={colors.ink} />
          : <Ionicons name={icon} size={36} color={colors.ink} />}
      </View>
      <Text accessibilityRole="header" style={styles.stateTitle}>{title}</Text>
      <Text style={styles.stateMessage}>{message}</Text>
      {action && (
        <View style={styles.stateAction}>
          <Button label={action.label} onPress={action.onPress} disabled={action.disabled} testID="library-state-action" />
        </View>
      )}
    </View>
  );
}

function HomeCard({
  title, description, icon, tint, onPress, disabled, testID,
}: {
  title: string;
  description: string;
  icon: IconName;
  tint: string;
  onPress(): void;
  disabled: boolean;
  testID: string;
}) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={title + ' 보기'}
      accessibilityState={{ disabled }} disabled={disabled} onPress={onPress} testID={testID}
      style={({ pressed }) => [styles.homeCard, disabled && styles.disabledOpacity, pressed && styles.pressed]}
    >
      <View style={[styles.homeIcon, { backgroundColor: tint }]}><Ionicons name={icon} size={29} color={colors.ink} /></View>
      <View style={styles.cardContent}>
        <Text style={styles.homeCardTitle}>{title}</Text>
        <Text style={styles.cardDescription}>{description}</Text>
      </View>
      <Ionicons name="chevron-forward" size={20} color={colors.muted} />
    </Pressable>
  );
}

function JournalRow({ item, onPress, disabled }: {
  item: JournalListItem;
  onPress(): void;
  disabled: boolean;
}) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={journalTitle(item) + ' 열기'}
      accessibilityState={{ disabled }} disabled={disabled} onPress={onPress}
      style={({ pressed }) => [styles.listCard, disabled && styles.disabledOpacity, pressed && styles.pressed]}
      testID={'library-journal-' + item.recordId}
    >
      <View style={[styles.listIcon, { backgroundColor: colors.green }]}>
        <Ionicons name="document-text-outline" size={23} color={colors.greenInk} />
      </View>
      <View style={styles.cardContent}>
        <View style={styles.journalLabelRow}>
          <Text style={styles.itemTitle}>{journalTitle(item)}</Text>
          <View style={styles.completeBadge}><Text style={styles.completeBadgeText}>완료</Text></View>
        </View>
        <Text style={styles.itemSubtitle}>{item.childLabel || item.childId}</Text>
        {(item.periodLabel || item.dateLabel) && (
          <Text style={styles.itemSubtitle}>{item.periodLabel || item.dateLabel}</Text>
        )}
      </View>
      <Ionicons name="chevron-forward" size={18} color={colors.muted} />
    </Pressable>
  );
}

export function LibraryView({ state, actions, onGoToRecording }: LibraryViewProps) {
  const locked = state.navigationBusy || state.deleting || !!state.syncing;
  const recordings = state.recordings.status === 'ready' ? state.recordings.data : emptyRecordings;
  const recordingsOffset = useRef(0);
  const recordingsList = useRef<SectionList<SavedRecording, RecordingSection>>(null);
  const restorePending = useRef(true);
  const lastRoute = useRef(state.route);
  if (lastRoute.current !== state.route) {
    if (state.route === 'recordings') restorePending.current = true;
    lastRoute.current = state.route;
  }
  const sections = useMemo(() => {
    const groups = new Map<string, SavedRecording[]>();
    for (const recording of recordings) {
      const group = groups.get(recording.dateKey) || [];
      group.push(recording);
      groups.set(recording.dateKey, group);
    }
    return [...groups.entries()]
      .sort(([left], [right]) => right.localeCompare(left))
      .map(([title, data]) => ({
        title, data: [...data].sort((left, right) => right.fileName.localeCompare(left.fileName)),
      }));
  }, [recordings]);

  function restoreScroll() {
    if (!restorePending.current || recordings.length === 0) return;
    requestAnimationFrame(() => {
      recordingsList.current?.getScrollResponder()?.scrollTo({
        x: 0, y: recordingsOffset.current, animated: false,
      });
      restorePending.current = false;
    });
  }

  const notice = state.deletePrompt ? null : <Notice message={state.notice} />;

  function recordingListPanel() {
    const load = state.recordings;
    if (load.status === 'idle' || load.status === 'loading') {
      return <StatePanel icon="mic-outline" title="녹음을 불러오고 있어요" message="이 기기에 저장된 녹음을 확인하고 있어요." loading />;
    }
    if (load.status === 'unavailable') {
      return <StatePanel icon="phone-portrait-outline" title="녹음한 기기에서 확인해 주세요" message={load.message} />;
    }
    if (load.status === 'error') {
      return <StatePanel icon="alert-circle-outline" title="녹음을 불러오지 못했어요" message={load.message}
        action={{ label: '다시 불러오기', onPress: actions.refresh, disabled: locked }} />;
    }
    return <StatePanel icon="mic-outline" title="아직 저장된 녹음이 없어요"
      message="기억해 둘 관찰을 녹음하면 날짜별로 모아 볼 수 있어요."
      action={{ label: '녹음하러 가기', onPress: onGoToRecording, disabled: locked }} />;
  }

  function journalListPanel() {
    const load = state.journalArchive ?? state.journals;
    if (load.status === 'idle' || load.status === 'loading') {
      return <StatePanel icon="document-text-outline" title="관찰일지를 불러오고 있어요" message="작성된 기록을 확인하고 있어요." loading />;
    }
    if (load.status === 'unavailable') {
      return <StatePanel icon="link-outline" title="관찰일지 연결을 준비 중이에요" message={load.message} />;
    }
    if (load.status === 'error') {
      return <StatePanel icon="alert-circle-outline" title="관찰일지를 불러오지 못했어요" message={load.message}
        action={{ label: '다시 불러오기', onPress: actions.refresh, disabled: locked }} />;
    }
    return <StatePanel icon="document-text-outline" title="아직 저장된 관찰일지가 없어요"
      message="검토를 마치고 확정한 관찰일지가 여기에 모여요." />;
  }

  if (state.route === 'home') {
    return (
      <ScrollView style={styles.fill} contentContainerStyle={styles.content}>
        <Header title="보관함" subtitle="남겨 둔 순간과 기록을 다시 살펴보세요." />
        {notice}
        <HomeCard title="녹음 파일" description="날짜별로 모아 둔 목소리를 다시 들어요."
          icon="mic-outline" tint={colors.yellowLight} onPress={actions.showRecordings}
          disabled={locked} testID="library-home-recordings" />
        <HomeCard title="작성한 관찰일지" description="선생님이 검토하고 확정한 기록을 읽어요."
          icon="document-text-outline" tint={colors.green} onPress={actions.showJournals}
          disabled={locked} testID="library-home-journals" />
      </ScrollView>
    );
  }

  if (state.route === 'recordings') {
    return (
      <SectionList
        ref={recordingsList}
        style={styles.fill} contentContainerStyle={styles.content}
        sections={sections} keyExtractor={(item) => item.uri}
        ListHeaderComponent={<>
          <Header title="녹음 파일" subtitle="연결되어 있으면 새 녹음은 자동으로 서버에 저장돼요. 새로고침으로 바로 확인할 수 있어요."
            onBack={actions.back} onRefresh={actions.refresh} busy={locked} />
          {actions.importFiles && state.recordings.status !== 'unavailable' && (
            <View style={styles.importAction}>
              <Button label="녹음 파일 올리기 (여러 개 선택 가능)" icon="cloud-upload-outline" secondary
                onPress={actions.importFiles} disabled={locked} busy={!!state.syncing} testID="library-import" />
            </View>
          )}
          {notice}
        </>}
        ListEmptyComponent={recordingListPanel()}
        renderSectionHeader={({ section }) => (
          <View style={styles.sectionHeader}>
            <Text accessibilityRole="header" style={styles.sectionTitle}>{dateText(section.title)}</Text>
            <Text style={styles.sectionCount}>{section.data.length}개</Text>
          </View>
        )}
        renderItem={({ item }) => (
          <Pressable accessibilityRole="button"
            accessibilityLabel={dateText(item.dateKey) + ' ' + recordingLabel(item) + ' 열기'}
            accessibilityState={{ disabled: locked }} disabled={locked} onPress={() => actions.openRecording(item)}
            style={({ pressed }) => [styles.listCard, locked && styles.disabledOpacity, pressed && styles.pressed]}
            testID={'library-recording-' + item.fileName}
          >
            <View style={[styles.listIcon, { backgroundColor: colors.yellowLight }]}>
              <Ionicons name="mic-outline" size={23} color={colors.ink} />
            </View>
            <View style={styles.cardContent}>
              <Text style={styles.itemTitle}>{recordingLabel(item)}</Text>
              <Text style={styles.itemFileName}>{item.fileName}</Text>
              {item.syncLabel && <Text style={styles.itemSubtitle}>{item.syncLabel}</Text>}
            </View>
            <Ionicons name="play-circle-outline" size={25} color={colors.muted} />
          </Pressable>
        )}
        stickySectionHeadersEnabled={false}
        initialNumToRender={12} maxToRenderPerBatch={12} windowSize={7}
        onScroll={(event) => { if (!restorePending.current) recordingsOffset.current = event.nativeEvent.contentOffset.y; }}
        scrollEventThrottle={32}
        onLayout={restoreScroll} onContentSizeChange={restoreScroll}
        testID="library-recordings-list"
      />
    );
  }

  if (state.route === 'journals') {
    if (state.journalArchive) {
      const archive = state.journalArchive;
      const header = <Header title="작성한 관찰일지" subtitle="날짜를 누르거나 좌우로 넘겨 기록을 확인해요."
        onBack={actions.back} onRefresh={actions.refresh} busy={locked} />;
      return archive.status === 'ready' && archive.data.length > 0 ? (
        <View style={styles.fill}>
          <View style={styles.archiveHeader}>{header}{notice}</View>
          <JournalArchive records={archive.data} />
        </View>
      ) : (
        <ScrollView style={styles.fill} contentContainerStyle={styles.content}>
          {header}{notice}{journalListPanel()}
        </ScrollView>
      );
    }
    const data = state.journals.status === 'ready' ? state.journals.data : [];
    return (
      <FlatList
        style={styles.fill} contentContainerStyle={styles.content}
        data={data} keyExtractor={(item) => item.recordId}
        ListHeaderComponent={<>
          <Header title="작성한 관찰일지" subtitle="검토를 마친 기록을 있는 그대로 확인해요."
            onBack={actions.back} onRefresh={actions.refresh} busy={locked} />
          {notice}
        </>}
        ListEmptyComponent={journalListPanel()}
        renderItem={({ item }) => <JournalRow item={item} onPress={() => actions.openJournal(item)} disabled={locked} />}
        initialNumToRender={12} maxToRenderPerBatch={12} windowSize={7}
        testID="library-journals-list"
      />
    );
  }

  if (state.route === 'journal') {
    const detail = state.journalDetail;
    let body;
    if (detail.status === 'ready') {
      const journal = detail.data;
      body = (
        <View style={styles.journalCard}>
          <View style={styles.journalLabelRow}>
            <Text style={styles.overline}>관찰일지</Text>
            <View style={styles.completeBadge}><Text style={styles.completeBadgeText}>완료</Text></View>
          </View>
          <Text accessibilityRole="header" style={styles.detailTitle}>{journalTitle(journal)}</Text>
          <View style={styles.metadata}>
            <Text style={styles.metadataText}>{journal.childLabel || journal.childId}</Text>
            {journal.periodLabel && <Text style={styles.metadataText}>{journal.periodLabel}</Text>}
            {journal.dateLabel && <Text style={styles.metadataText}>{journal.dateLabel}</Text>}
          </View>
          <View style={styles.divider} />
          <Text selectable style={styles.finalText} testID="library-journal-text">{journal.finalText}</Text>
        </View>
      );
    } else if (detail.status === 'idle' || detail.status === 'loading') {
      body = <StatePanel icon="document-text-outline" title="관찰일지를 불러오고 있어요" message="확정된 기록 내용을 확인하고 있어요." loading />;
    } else if (detail.status === 'error' || detail.status === 'unavailable') {
      body = <StatePanel icon={detail.status === 'unavailable' ? 'link-outline' : 'alert-circle-outline'}
        title={detail.status === 'unavailable' ? '관찰일지 연결을 준비 중이에요' : '관찰일지를 불러오지 못했어요'}
        message={detail.message}
        action={detail.status === 'error' ? { label: '다시 불러오기', onPress: actions.refresh, disabled: locked } : undefined} />;
    }
    return (
      <ScrollView style={styles.fill} contentContainerStyle={styles.content}>
        <Header title="관찰일지 보기" onBack={actions.back} busy={locked} />
        {notice}{body}
      </ScrollView>
    );
  }

  const recording = state.selectedRecording;
  const player = state.player;
  const loading = player.phase === 'idle' || player.phase === 'loading';
  const playbackDisabled = locked || loading || player.phase === 'error' || !recording;
  const progress = player.duration !== null && player.duration > 0
    ? Math.min(1, Math.max(0, player.currentTime / player.duration)) : 0;
  const playLabel = player.phase === 'playing' ? '일시정지' : player.phase === 'finished' ? '다시 재생' : '재생';
  return (
    <View style={styles.fill}>
      <ScrollView style={styles.fill} contentContainerStyle={styles.content}>
        <Header title="녹음 듣기" onBack={actions.back} busy={locked} />
        {notice}
        {recording ? <>
          <View style={styles.playerCard}>
            <View style={styles.playerIllustration}><Ionicons name="musical-notes-outline" size={45} color={colors.ink} /></View>
            <Text style={styles.recordingDate}>{dateText(recording.dateKey)}</Text>
            <Text accessibilityRole="header" style={styles.detailTitle}>{recordingLabel(recording)}</Text>
            <Text selectable style={styles.detailFileName}>{recording.fileName}</Text>
            <View
              accessibilityRole="progressbar" accessibilityLabel="녹음 재생 진행"
              accessibilityValue={player.duration === null ? { text: '전체 길이 확인 중' }
                : { min: 0, max: player.duration, now: Math.min(player.currentTime, player.duration), text: playbackTime(player.currentTime) + ' / ' + playbackTime(player.duration) }}
              style={styles.progressTrack}
            >
              <View style={[styles.progressFill, { width: (String(progress * 100) + '%') as DimensionValue }]} />
            </View>
            <View style={styles.timeRow}>
              <Text style={styles.timeText} testID="library-current-time">{playbackTime(player.currentTime)}</Text>
              <Text style={styles.timeText} testID="library-duration">
                {player.duration === null ? '길이 확인 중' : playbackTime(player.duration)}
              </Text>
            </View>
            {player.message && <Text accessibilityRole="alert" style={styles.playerMessage}>{player.message}</Text>}
            {loading && <Text style={styles.playerHelp}>녹음을 준비하고 있어요.</Text>}
            <View style={styles.playbackActions}>
              <Button label="처음부터" icon="play-skip-back" secondary disabled={playbackDisabled}
                onPress={actions.restart} testID="library-restart" />
              <Button label={loading ? '불러오는 중…' : playLabel} busy={loading}
                icon={player.phase === 'playing' ? 'pause' : 'play'} disabled={playbackDisabled}
                onPress={actions.togglePlay} testID="library-play" />
            </View>
            {player.phase === 'error' && <Button label="재생 다시 시도" icon="refresh-outline"
              disabled={locked} onPress={actions.retryPlayback} testID="library-play-retry" />}
          </View>
          <View style={styles.deleteSection}>
            <Button label="녹음 삭제" icon="trash-outline" secondary disabled={locked}
              onPress={actions.requestDelete} testID="library-delete" />
          </View>
        </> : <StatePanel icon="alert-circle-outline" title="녹음을 확인할 수 없어요" message="목록으로 돌아가 녹음을 다시 선택해 주세요." />}
      </ScrollView>

      <Modal visible={state.deletePrompt} transparent animationType="fade"
        onRequestClose={() => { if (!locked) actions.cancelDelete(); }}
      >
        <View style={workStyles.overlay}>
          <View accessibilityViewIsModal style={workStyles.dialog}>
            <View style={styles.deleteIcon}><Ionicons name="trash-outline" size={27} color={colors.rose} /></View>
            <Text accessibilityRole="header" style={styles.modalTitle}>녹음을 삭제할까요?</Text>
            <Text selectable style={styles.modalFileName}>{recording?.fileName}</Text>
            <Text style={styles.modalDescription}>삭제한 녹음은 복구할 수 없어요.{'\n'}파일을 확인한 뒤 삭제해 주세요.</Text>
            <Notice message={state.notice} />
            {recording?.location === 'both' && <View style={styles.stack}>
              <Button label="기기에서만 삭제" secondary disabled={locked} onPress={() => actions.confirmDelete('device')} />
              <Button label="서버에서만 삭제" secondary disabled={locked} onPress={() => actions.confirmDelete('server')} />
            </View>}
            <View style={styles.modalActions}>
              <Button label="취소" secondary disabled={locked} onPress={actions.cancelDelete} testID="library-delete-cancel" />
              <Button label={state.deleting ? '삭제 중…' : recording?.location === 'both' ? '기기·서버 모두 삭제' : recording?.location === 'server' ? '서버에서 삭제' : '기기에서 삭제'} danger busy={state.deleting}
                disabled={locked} onPress={() => actions.confirmDelete(recording?.location === 'both' ? 'both' : recording?.location === 'server' ? 'server' : 'device')} testID="library-delete-confirm" />
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  // 다른 탭과 같은 좌우 여백·제목 위치를 쓴다.
  content: { paddingHorizontal: layout.gutter, paddingTop: space.xs, paddingBottom: space.xxl, flexGrow: 1 },
  archiveHeader: { paddingHorizontal: layout.gutter, paddingTop: space.xs },
  header: { marginBottom: space.lg },
  navigationRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: space.sm },
  backButton: { flexDirection: 'row', alignItems: 'center', gap: 2, minHeight: layout.control, paddingRight: space.md },
  backLabel: { color: colors.ink, fontSize: font.label, fontWeight: '700' },
  iconButton: { width: layout.control, height: layout.control, alignItems: 'center', justifyContent: 'center', borderRadius: radius.pill },
  subtitle: { marginTop: space.xs },
  homeCard: { flexDirection: 'row', alignItems: 'center', gap: space.md, borderWidth: 1, borderColor: colors.line, borderRadius: radius.lg, backgroundColor: colors.white, padding: space.lg, marginBottom: space.md },
  homeIcon: { width: 52, height: 52, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  cardContent: { flex: 1, gap: space.xs },
  homeCardTitle: { color: colors.ink, fontSize: font.subheading, fontWeight: '700', lineHeight: 23 },
  cardDescription: { color: colors.muted, fontSize: font.caption, lineHeight: 19 },
  notice: { marginBottom: space.lg },
  stateCard: { backgroundColor: colors.white, paddingHorizontal: space.xl, paddingVertical: 32, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, alignItems: 'center', marginBottom: space.md },
  stateIcon: { width: 72, height: 72, borderRadius: radius.lg, backgroundColor: colors.yellowLight, alignItems: 'center', justifyContent: 'center', marginBottom: space.lg },
  stateTitle: { fontSize: font.heading, color: colors.ink, fontWeight: '800', textAlign: 'center', lineHeight: 26 },
  stateMessage: { color: colors.muted, fontSize: font.caption, textAlign: 'center', lineHeight: 19, marginTop: space.sm },
  stateAction: { alignSelf: 'stretch', marginTop: space.xl },
  shrink: { flexShrink: 1 },
  dangerButton: { backgroundColor: colors.rose },
  pressed: { opacity: 0.78 },
  disabledOpacity: { opacity: 0.5 },
  importAction: { marginBottom: space.md },
  stack: { gap: space.sm },
  sectionHeader: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingVertical: space.md, backgroundColor: colors.background },
  sectionTitle: { fontSize: font.label, fontWeight: '700', lineHeight: 20, color: colors.ink },
  sectionCount: { fontSize: font.small, color: colors.muted },
  listCard: { flexDirection: 'row', alignItems: 'center', gap: space.md, backgroundColor: colors.white, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, padding: space.lg, marginBottom: space.md },
  listIcon: { width: 44, height: 44, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  itemTitle: { color: colors.ink, fontSize: font.label, fontWeight: '700', lineHeight: 20, flexShrink: 1 },
  itemFileName: { color: colors.muted, fontSize: font.small, lineHeight: 17 },
  itemSubtitle: { color: colors.muted, fontSize: font.small, lineHeight: 17 },
  journalLabelRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space.sm },
  completeBadge: { backgroundColor: colors.green, borderRadius: radius.pill, paddingHorizontal: space.sm, paddingVertical: 2 },
  completeBadgeText: { color: colors.greenInk, fontSize: font.small, fontWeight: '700' },
  journalCard: { backgroundColor: colors.white, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, padding: space.xl },
  overline: { color: colors.greenInk, fontSize: font.small, fontWeight: '700' },
  detailTitle: { color: colors.ink, fontSize: font.heading, fontWeight: '800', lineHeight: 26, marginTop: space.sm },
  metadata: { gap: space.xs, marginTop: space.md },
  metadataText: { color: colors.muted, fontSize: font.small, lineHeight: 17 },
  divider: { height: 1, backgroundColor: colors.line, marginVertical: space.xl },
  finalText: { color: colors.ink, fontSize: font.body, lineHeight: 28 },
  playerCard: { alignItems: 'center', backgroundColor: colors.white, borderRadius: radius.lg, padding: space.xl, borderWidth: 1, borderColor: colors.line },
  playerIllustration: { width: 88, height: 88, borderRadius: radius.lg, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.yellowLight, marginBottom: space.xl },
  recordingDate: { color: colors.muted, fontSize: font.small, lineHeight: 17 },
  detailFileName: { color: colors.muted, fontSize: font.small, lineHeight: 17, textAlign: 'center', marginTop: space.sm, marginBottom: space.xl },
  progressTrack: { alignSelf: 'stretch', height: 6, borderRadius: 3, backgroundColor: colors.line, overflow: 'hidden' },
  progressFill: { height: 6, borderRadius: 3, backgroundColor: colors.ink },
  timeRow: { alignSelf: 'stretch', flexDirection: 'row', justifyContent: 'space-between', gap: space.sm, marginTop: space.sm, marginBottom: space.xl },
  timeText: { color: colors.muted, fontSize: font.small, fontVariant: ['tabular-nums'] },
  playbackActions: { alignSelf: 'stretch', flexDirection: 'row', gap: space.sm, justifyContent: 'center', marginBottom: space.sm },
  playerMessage: { color: colors.rose, fontSize: font.caption, lineHeight: 19, textAlign: 'center', marginBottom: space.md },
  playerHelp: { color: colors.muted, fontSize: font.caption, lineHeight: 19, marginBottom: space.md },
  deleteSection: { alignItems: 'center', marginTop: space.xl },
  deleteIcon: { alignSelf: 'center', width: 64, height: 64, borderRadius: radius.lg, backgroundColor: colors.pink, alignItems: 'center', justifyContent: 'center', marginBottom: space.xs },
  modalTitle: { color: colors.ink, fontSize: font.heading, fontWeight: '800', lineHeight: 26, textAlign: 'center' },
  modalFileName: { color: colors.ink, fontSize: font.small, lineHeight: 17, textAlign: 'center' },
  modalDescription: { color: colors.muted, fontSize: font.caption, lineHeight: 19, textAlign: 'center', marginBottom: space.sm },
  modalActions: { flexDirection: 'row', gap: space.sm, justifyContent: 'center' },
});
