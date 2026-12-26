"use client";

import { useSyncExternalStore } from "react";
import { getUser, subscribeAuth } from "@/lib/auth";

export function useAuthUser() {
  return useSyncExternalStore(subscribeAuth, getUser, () => null);
}
