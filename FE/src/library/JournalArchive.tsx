import { useMemo, useRef, useState } from 'react';
import { FlatList, ScrollView, StyleSheet, Text, View } from 'react-native';
import type { JournalArchiveEntry } from '../api/v2';
import { DateArrow, DatePicker } from '../ui/DatePicker';
import { layout, space } from '../ui/theme';
import { WorkMessage, workStyles } from '../ui/WorkFields';
import { hasRoom, pageSize, type Box } from './archiveLayout';

type Page = { date: string; records: JournalArchiveEntry[] };

export function JournalArchive({ records }: { records: JournalArchiveEntry[] }) {
  const pages = useMemo(() => {
    const groups = new Map<string, JournalArchiveEntry[]>();
    for (const record of records) {
      const group = groups.get(record.observed_date);
      if (group) group.push(record);
      else groups.set(record.observed_date, [record]);
    }
    return Array.from(groups, ([date, items]) => ({ date, records: items }));
  }, [records]);
  const dates = useMemo(() => new Set(pages.map(page => page.date)), [pages]);
  const [box, setBox] = useState<Box>({ width: 0, height: 0 });
  const { width } = box;
  const [index, setIndex] = useState(pages.length - 1);
  const list = useRef<FlatList<Page>>(null);
  const move = (next: number) => list.current?.scrollToOffset({ offset: next * width, animated: true });

  function chooseDate(date: string | null) {
    const next = pages.findIndex(page => page.date === date);
    if (next < 0 || next === index) return;
    list.current?.scrollToOffset({ offset: next * width, animated: false });
    setIndex(next);
  }

  return <View style={styles.fill}>
    <View style={[workStyles.stepper, styles.dateRow]}>
      <DateArrow name="chevron-back" label="이전 관찰일지 날짜" disabled={!width || index === 0}
        onPress={() => move(index - 1)} />
      <View style={[workStyles.stepperValue, styles.dateLabel]} accessibilityLiveRegion="polite">
        <DatePicker label="관찰일지 날짜" value={pages[index].date} onChange={chooseDate} compact
          min={pages[0].date} max={pages[pages.length - 1].date} availableDates={dates} disabled={!width} />
        <Text style={[workStyles.hint, styles.count]}>{index + 1} / {pages.length}</Text>
      </View>
      <DateArrow name="chevron-forward" label="다음 관찰일지 날짜" disabled={!width || index === pages.length - 1}
        onPress={() => move(index + 1)} />
    </View>
    <View style={styles.fill} onLayout={event => setBox({
      width: event.nativeEvent.layout.width, height: event.nativeEvent.layout.height })}>
      {hasRoom(box) && <FlatList key={width + 'x' + box.height} ref={list} style={styles.fill} data={pages}
        keyExtractor={page => page.date} horizontal pagingEnabled showsHorizontalScrollIndicator={false}
        initialScrollIndex={index} initialNumToRender={3} windowSize={5} scrollEventThrottle={16}
        getItemLayout={(_, position) => ({ length: width, offset: position * width, index: position })}
        onScroll={event => setIndex(Math.max(0, Math.min(pages.length - 1,
          Math.round(event.nativeEvent.contentOffset.x / width))))}
        testID="journal-archive-pages"
        renderItem={({ item, index: position }) => <ScrollView style={pageSize(box)}
          aria-hidden={index !== position} accessibilityElementsHidden={index !== position}
          importantForAccessibility={index !== position ? 'no-hide-descendants' : 'auto'}
          contentContainerStyle={styles.page}>
          {item.records.map(record => {
            const metadata = [record.places.join(', '), record.times.join(', ')].filter(Boolean).join(' · ');
            return <View key={record.child_id} style={workStyles.panel}>
              <Text accessibilityRole="header" style={workStyles.title}>{record.child_name}</Text>
              {record.areas.length > 0 && <WorkMessage>관찰영역 · {record.areas.join(', ')}</WorkMessage>}
              {!!metadata && <WorkMessage>{metadata}</WorkMessage>}
              <Text selectable style={workStyles.body}>{record.content}</Text>
            </View>;
          })}
        </ScrollView>} />}
    </View>
  </View>;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  // 날짜 칸 아래에 쪽수가 붙으므로 화살표는 날짜 칸과 같은 높이(위쪽)에 맞춘다.
  dateRow: { paddingHorizontal: layout.gutter, alignItems: 'flex-start' },
  dateLabel: { gap: space.xs },
  count: { textAlign: 'center' },
  page: { paddingHorizontal: layout.gutter, paddingTop: space.lg, paddingBottom: space.xxl, gap: space.lg },
});
