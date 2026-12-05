import { Ionicons } from '@expo/vector-icons';
import { useRef, useState, type ComponentProps, type ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native';
import { errorMessage } from '../api/client';
import { colors, font, layout, radius, space } from './theme';

export function useWorkAction() {
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(action: () => Promise<void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}

export function WorkButton({ label, onPress, disabled, secondary, busy, icon }: {
  label: string; onPress(): void; disabled?: boolean; secondary?: boolean; busy?: boolean;
  icon?: ComponentProps<typeof Ionicons>['name'];
}) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label}
      accessibilityState={{ disabled: disabled || busy, busy }} onPress={onPress} disabled={disabled || busy}
      style={({ pressed }) => [workStyles.button, icon && workStyles.iconButton, secondary && workStyles.secondary,
        (disabled || busy) && workStyles.disabled, pressed && workStyles.pressed]}>
      {busy ? <ActivityIndicator color={colors.ink} />
        : icon ? <Ionicons name={icon} size={20} color={colors.ink} accessible={false} />
        : <Text style={workStyles.buttonText}>{label}</Text>}
    </Pressable>
  );
}

export function WorkChoice({ label, selected, onPress, disabled, checkbox }: {
  label: string; selected: boolean; onPress(): void; disabled?: boolean; checkbox?: boolean;
}) {
  return (
    <Pressable accessibilityRole={checkbox ? 'checkbox' : 'radio'} accessibilityLabel={label} aria-checked={selected}
      accessibilityState={{ checked: selected, disabled }}
      disabled={disabled} onPress={onPress}
      style={[workStyles.choice, selected && workStyles.choiceSelected, disabled && workStyles.disabled]}>
      <Text style={[workStyles.choiceText, selected && workStyles.choiceTextSelected]}>{label}</Text>
    </Pressable>
  );
}

// 화면 맨 위의 큰 갈래(알림장/관찰일지)를 고르는 구간 선택. 그 아래 작은 갈래는 WorkChoice 칩을 쓴다.
export function WorkSegment<T extends string>({ label, options, value, onChange }: {
  label: string; options: readonly T[]; value: T; onChange(value: T): void;
}) {
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={workStyles.segment}>
      {options.map(option => {
        const selected = option === value;
        return (
          <Pressable key={option} accessibilityRole="radio" accessibilityLabel={option} aria-checked={selected}
            accessibilityState={{ checked: selected }} onPress={() => onChange(option)}
            style={({ pressed }) => [workStyles.segmentItem, selected && workStyles.segmentItemSelected,
              pressed && !selected && workStyles.pressed]}>
            <Text style={[workStyles.segmentText, selected && workStyles.segmentTextSelected]}>{option}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function WorkField({ label, inputAccessory, ...props }: TextInputProps & { label: string; inputAccessory?: ReactNode }) {
  const input = <TextInput accessibilityLabel={label} placeholderTextColor={colors.muted}
    {...props} style={[workStyles.input, props.multiline && workStyles.multiline, props.style]} />;
  return (
    <View style={workStyles.field}>
      <Text style={workStyles.label}>{label}</Text>
      {inputAccessory ? <View>{input}{inputAccessory}</View> : input}
    </View>
  );
}

export function WorkMessage({ children, error }: { children: ReactNode; error?: boolean }) {
  return <Text accessibilityRole={error ? 'alert' : undefined} accessibilityLiveRegion="polite"
    style={error ? workStyles.error : workStyles.hint}>{children}</Text>;
}

export const workStyles = StyleSheet.create({
  // 화면 틀: 모든 화면의 좌우 여백과 제목 위치를 맞춘다.
  pageHeader: { paddingHorizontal: layout.gutter, paddingTop: space.xs, paddingBottom: space.md, gap: space.md },
  content: { paddingHorizontal: layout.gutter, paddingTop: space.xs, paddingBottom: space.xxl, gap: space.lg },
  panel: { backgroundColor: colors.white, padding: space.lg, borderWidth: 1, borderColor: colors.line,
    borderRadius: radius.lg, gap: space.md },
  raised: { zIndex: 1 },
  row: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: space.sm },
  between: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: space.sm },
  // 날짜·분기처럼 양 끝 화살표 사이에 값을 두는 줄
  stepper: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  stepperValue: { flex: 1 },
  stepperLabel: { flex: 1, textAlign: 'center' },
  // 글자
  heading: { color: colors.ink, fontSize: font.title, lineHeight: 32, fontWeight: '800', letterSpacing: -0.5 },
  section: { color: colors.ink, fontSize: font.heading, lineHeight: 26, fontWeight: '800' },
  title: { color: colors.ink, fontSize: font.subheading, lineHeight: 23, fontWeight: '700' },
  label: { color: colors.ink, fontSize: font.label, lineHeight: 20, fontWeight: '700' },
  body: { color: colors.ink, fontSize: font.body, lineHeight: 22 },
  hint: { color: colors.muted, fontSize: font.caption, lineHeight: 19 },
  small: { color: colors.muted, fontSize: font.small, lineHeight: 17 },
  error: { color: colors.rose, fontSize: font.label, lineHeight: 21 },
  // 입력칸
  field: { gap: 6 },
  input: { minHeight: layout.control, paddingHorizontal: space.md, paddingVertical: 10, borderWidth: 1,
    borderColor: colors.line, borderRadius: radius.md, backgroundColor: colors.background, color: colors.ink, fontSize: 16 },
  multiline: { minHeight: 88, textAlignVertical: 'top' },
  // 버튼: 기본 높이 46, 로그인·녹음 같은 큰 버튼 52
  button: { minHeight: layout.control, backgroundColor: colors.yellow, paddingHorizontal: space.lg, paddingVertical: 10,
    borderRadius: radius.md, flexDirection: 'row', gap: space.sm, alignItems: 'center', justifyContent: 'center' },
  buttonLarge: { minHeight: layout.controlLarge, paddingHorizontal: space.xl },
  iconButton: { width: layout.control, paddingHorizontal: 0, paddingVertical: 0 },
  buttonText: { color: colors.ink, fontSize: font.label, fontWeight: '700', textAlign: 'center' },
  buttonLargeText: { fontSize: font.body, fontWeight: '800' },
  secondary: { backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  disabled: { opacity: 0.5 },
  pressed: { opacity: 0.78 },
  // 선택 칩
  choice: { minHeight: layout.chip, paddingHorizontal: 14, paddingVertical: 7, borderRadius: radius.pill,
    backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, justifyContent: 'center' },
  choiceSelected: { backgroundColor: colors.green, borderColor: colors.greenInk },
  choiceText: { color: colors.ink, fontSize: font.caption },
  choiceTextSelected: { color: colors.greenInk, fontWeight: '700' },
  // 구간 선택(WorkSegment)
  segment: { flexDirection: 'row', backgroundColor: colors.surfaceMuted, borderRadius: radius.md, padding: space.xs,
    gap: space.xs },
  segmentItem: { flex: 1, minHeight: 38, borderRadius: radius.sm, borderWidth: 1, borderColor: 'transparent',
    alignItems: 'center', justifyContent: 'center', paddingHorizontal: space.sm },
  segmentItemSelected: { backgroundColor: colors.white, borderColor: colors.line },
  segmentText: { color: colors.muted, fontSize: font.label, fontWeight: '700' },
  segmentTextSelected: { color: colors.ink, fontWeight: '800' },
  // 안내 상자: 기본(노랑)·완료(초록)·오류(분홍)
  notice: { borderRadius: radius.md, padding: space.md, backgroundColor: colors.yellowLight, flexDirection: 'row',
    gap: space.sm, alignItems: 'flex-start' },
  noticeSuccess: { backgroundColor: colors.green },
  noticeError: { backgroundColor: colors.roseLight },
  noticeText: { flex: 1, color: colors.ink, fontSize: font.caption, lineHeight: 19 },
  noticeSuccessText: { color: colors.greenInk },
  noticeErrorText: { color: colors.roseInk },
  // 대화상자
  overlay: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: colors.overlay, padding: space.xl },
  dialog: { width: '100%', maxWidth: layout.dialogWidth, backgroundColor: colors.white, borderRadius: radius.lg,
    padding: space.xl, gap: space.md },
});
