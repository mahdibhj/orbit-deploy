"use client";

import { create } from "zustand";

export type Toast = { id: number; title: string; description?: string; tone: "success" | "error" | "info" };

type ToastState = {
  toasts: Toast[];
  push: (toast: Omit<Toast, "id">) => void;
  dismiss: (id: number) => void;
};

let next = 1;

export const useToasts = create<ToastState>((set, get) => ({
  toasts: [],
  push: (toast) => {
    const id = next++;
    set({ toasts: [...get().toasts.slice(-3), { ...toast, id }] });
    setTimeout(() => get().dismiss(id), toast.tone === "error" ? 7000 : 4000);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

export const toast = {
  success: (title: string, description?: string) => useToasts.getState().push({ title, description, tone: "success" }),
  error: (title: string, description?: string) => useToasts.getState().push({ title, description, tone: "error" }),
  info: (title: string, description?: string) => useToasts.getState().push({ title, description, tone: "info" }),
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
