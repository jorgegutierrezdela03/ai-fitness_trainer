import type { ReactNode } from "react";
import { Pressable, View } from "react-native";
import Animated from "react-native-reanimated";

import { usePressAnimation } from "../hooks/usePressAnimation";
import { cn } from "../lib/cn";
import { selectableClassName } from "./Chip";

export interface SelectableRowProps {
  selected?: boolean;
  onPress?: () => void;
  accessibilityLabel?: string;
  className?: string;
  children: ReactNode;
}

/** Wide selectable item, the list counterpart of `Chip`. */
export function SelectableRow({ selected = false, onPress, accessibilityLabel, className, children }: SelectableRowProps) {
  const press = usePressAnimation({ pressedScale: 0.98, hoverScale: 1.01 });
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ selected }}
      onPress={onPress}
      onPressIn={press.onPressIn}
      onPressOut={press.onPressOut}
      onHoverIn={press.onHoverIn}
      onHoverOut={press.onHoverOut}
    >
      <Animated.View style={press.animatedStyle}>
        <View className={cn("rounded-2xl border px-3 py-2", selectableClassName(selected), className)}>{children}</View>
      </Animated.View>
    </Pressable>
  );
}
