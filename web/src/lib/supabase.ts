import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY

if (!url || !anonKey) {
  throw new Error('缺少 Supabase 設定：請在 web/.env.local 填入 VITE_SUPABASE_URL 與 VITE_SUPABASE_ANON_KEY（範例見 web/.env.example）')
}

/** 全站共用的 Supabase client（只用公開的 anon key）。 */
export const supabase = createClient(url, anonKey)
