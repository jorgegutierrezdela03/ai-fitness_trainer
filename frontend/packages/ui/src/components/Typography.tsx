import type { ReactNode } from "react";
import { Platform, Text, type TextProps, View, type ViewProps } from "react-native";

import { cn } from "../lib/cn";

const MONO = Platform.select({ web: "ui-monospace, Menlo, monospace", ios: "Menlo", default: "monospace" });

interface TextBaseProps extends Omit<TextProps, "children"> {
  children: ReactNode;
  className?: string;
}

/** Title of a card or section. */
export function SectionTitle({ children, className, ...props }: TextBaseProps) {
  return (
    <Text
      accessibilityRole="header"
      className={cn("text-lg font-semibold text-slate-900 dark:text-white", className)}
      {...props}
    >
      {children}
    </Text>
  );
}

/** Small uppercase label that opens a block inside a card. */
export function Eyebrow({ children, className, ...props }: TextBaseProps) {
  return (
    <Text
      className={cn("text-xs font-semibold uppercase tracking-widest text-cyan-700 dark:text-cyan-300", className)}
      {...props}
    >
      {children}
    </Text>
  );
}

/** Label of a field or a row inside a card. */
export function Label({ children, className, ...props }: TextBaseProps) {
  return (
    <Text className={cn("text-sm font-medium text-slate-800 dark:text-slate-100", className)} {...props}>
      {children}
    </Text>
  );
}

/** Running text. */
export function Body({ children, className, ...props }: TextBaseProps) {
  return (
    <Text className={cn("text-sm leading-5 text-slate-700 dark:text-slate-200", className)} {...props}>
      {children}
    </Text>
  );
}

/** Secondary text: hints, metadata and captions. */
export function Muted({ children, className, ...props }: TextBaseProps) {
  return (
    <Text className={cn("text-xs leading-4 text-slate-600 dark:text-slate-300", className)} {...props}>
      {children}
    </Text>
  );
}

/** Monospaced block for commands and raw model output. */
export function CodeBlock({ children, className }: { children: string; className?: string }) {
  return (
    <View className={cn("rounded-2xl bg-abyss-950/70 p-3", className)}>
      <Text selectable style={{ fontFamily: MONO }} className="text-xs leading-4 text-slate-200">
        {children}
      </Text>
    </View>
  );
}

export function BulletList({ items }: { items: string[] }) {
  return (
    <View className="gap-1">
      {items.map((item, index) => (
        <Body key={`${index}-${item}`}>{`•  ${item}`}</Body>
      ))}
    </View>
  );
}

/** Flat translucent block inside a card. It has no blur, so lists of them stay cheap. */
export function Inset({ className, children, ...props }: ViewProps & { className?: string }) {
  return (
    <View className={cn("gap-1.5 rounded-2xl border border-white/10 bg-white/40 p-3 dark:bg-white/5", className)} {...props}>
      {children}
    </View>
  );
}
