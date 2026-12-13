"use client";

import { create } from "zustand";

import type { User } from "@/lib/types";

type AuthStatus = "loading" | "authenticated" | "unauthenticated";

type AuthState = {
  user: User | null;
  status: AuthStatus;
  setUser: (user: User) => void;
  setAuthenticated: (user: User) => void;
  setUnauthenticated: () => void;
  setLoading: () => void;
};

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  status: "loading",
  setUser: (user) => set({ user }),
  setAuthenticated: (user) => set({ user, status: "authenticated" }),
  setUnauthenticated: () => set({ user: null, status: "unauthenticated" }),
  setLoading: () => set({ status: "loading" }),
}));
