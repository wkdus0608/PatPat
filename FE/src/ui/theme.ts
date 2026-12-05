export const colors = {
  background: '#FFFDF7',
  white: '#FFFFFF',
  ink: '#49372C',
  muted: '#81746A',
  line: '#F0EAE0',
  yellow: '#FDE79B',
  yellowLight: '#FEF4D2',
  cream: '#FFF9E8',
  green: '#E8F8E8',
  greenInk: '#387154',
  pink: '#FFE6E6',
  rose: '#B94E52',
  roseLight: '#FFF0EC',
  roseInk: '#984542',
  blue: '#E6F2FF',
  blueInk: '#497398',
  disabled: '#EEEAE3',
  surfaceMuted: '#F7F4EE',
  overlay: 'rgba(73, 55, 44, 0.4)',
  shade: 'rgba(33, 29, 25, 0.15)',
} as const;

// 화면 전체가 같은 모서리·간격·크기를 쓰도록 모은 기준값이다(2026-12-05 디자인 통일).
export const radius = { sm: 8, md: 12, lg: 20, pill: 999 } as const;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 20, xxl: 24 } as const;

export const layout = {
  gutter: 20, // 모든 화면의 좌우 여백
  maxWidth: 540, // 넓은 화면에서 본문 최대 너비
  dialogWidth: 420, // 대화상자 최대 너비
  control: 46, // 버튼·입력칸 높이
  controlLarge: 52, // 로그인·녹음 같은 큰 버튼 높이
  chip: 36, // 선택 칩 높이
} as const;

export const font = { title: 24, heading: 18, subheading: 16, body: 15, label: 14, caption: 13, small: 12 } as const;
