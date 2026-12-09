import { createClient as createSupabaseClient, SupabaseClient } from "@supabase/supabase-js";

const supabaseUrl: string = ((import.meta as any).env?.VITE_SUPABASE_URL || "").trim();
const supabaseKey: string = ((import.meta as any).env?.VITE_SUPABASE_ANON_KEY || "").trim();

export const isSupabaseFrontendConfigured = Boolean(
  supabaseUrl.startsWith("https://") &&
  !supabaseUrl.includes("your-project-ref") &&
  supabaseKey &&
  !supabaseKey.includes("your-supabase")
);

export const getSupabaseClient = (): SupabaseClient | null => {
  if (!isSupabaseFrontendConfigured) return null;
  return createSupabaseClient(supabaseUrl, supabaseKey);
};

export const supabase: SupabaseClient | null = getSupabaseClient();
