import { View } from "react-native";

import { Button } from "../components/Button";
import { Muted } from "../components/Typography";
import { useAuth } from "./AuthProvider";

/** Signed-in user and logout. Shown in the header of every screen behind the login. */
export function AccountLine() {
  const { user, isAdmin, logout } = useAuth();
  if (!user) return null;
  return (
    <View className="flex-row flex-wrap items-center gap-2">
      <Muted>{`${user.email}${isAdmin ? " · Admin" : ""}`}</Muted>
      <Button variant="ghost" size="sm" onPress={() => void logout()}>
        Cerrar sesión
      </Button>
    </View>
  );
}
