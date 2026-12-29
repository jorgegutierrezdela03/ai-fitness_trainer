export { cn } from "./lib/cn";
export { type GradientColors, gradients, palette } from "./theme/tokens";

export {
  GlassBackdrop,
  type GlassBackdropProps,
  GlassProvider,
  useGlassBlurTarget,
} from "./glass/GlassProvider";
export { GlassSurface } from "./glass/GlassSurface";
export type { GlassSurfaceProps, GlassTint } from "./glass/types";

export { type PressAnimationOptions, usePressAnimation } from "./hooks/usePressAnimation";

export { Badge, type BadgeProps, badgeTextVariants, badgeVariants } from "./components/Badge";
export { Button, type ButtonProps, buttonTextVariants, buttonVariants } from "./components/Button";
export { Chip, type ChipProps, selectableClassName } from "./components/Chip";
export { GlassCard, type GlassCardProps, glassCardVariants } from "./components/GlassCard";
export { Input, inputFieldVariants, type InputProps } from "./components/Input";
export { Notice, type NoticeProps, StatusText, type StatusTextProps, type Tone } from "./components/Notice";
export {
  LoadingScreen,
  Screen,
  screenContentVariants,
  ScreenHeader,
  type ScreenHeaderProps,
  type ScreenProps,
} from "./components/Screen";
export { SelectableRow, type SelectableRowProps } from "./components/SelectableRow";
export { Body, BulletList, CodeBlock, Eyebrow, Inset, Label, Muted, SectionTitle } from "./components/Typography";

export { DemoScreen } from "./demo/DemoScreen";
export { GradientBackground, type GradientBackgroundProps } from "./demo/GradientBackground";

export { AccountLine } from "./auth/AccountLine";
export { AuthGate } from "./auth/AuthGate";
export { type AuthState, AuthProvider, useAuth } from "./auth/AuthProvider";
export { AuthScreen } from "./auth/AuthScreen";
export { CalendarScreen, type CalendarScreenProps } from "./calendar/CalendarScreen";
export { MetricsScreen, type MetricsScreenProps } from "./metrics/MetricsScreen";
export * from "./trainer/api";
export { CompletionButton, type CompletionButtonProps } from "./trainer/CompletionButton";
export { JudgePanel, type JudgePanelProps } from "./trainer/JudgePanel";
export { PlanView, ResultView, type ResultViewProps } from "./trainer/ResultView";
export { TrainerScreen, type TrainerScreenProps } from "./trainer/TrainerScreen";
