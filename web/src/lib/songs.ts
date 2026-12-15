import { supabase } from './supabase'

export type SongCard = { id: string; title: string; artist: string; youtube_id: string | null }

const CARD_COLUMNS = 'id, title, artist, youtube_id'

/** 跳脫 ilike 的萬用字元（% _）與跳脫字元本身（\），讓使用者輸入只當純文字比對。 */
export function escapeLike(q: string): string {
  return q.replace(/[\\%_]/g, '\\$&')
}

async function currentUserId(): Promise<string> {
  const { data } = await supabase.auth.getSession()
  const uid = data.session?.user.id
  if (!uid) throw new Error('尚未登入')
  return uid
}

/** 搜尋已完成的歌曲：q 空白時列出全部；只讀卡片欄位，不讀 sheet。 */
export async function searchSongs(q: string): Promise<SongCard[]> {
  const text = q.trim()
  let query = supabase.from('songs').select(CARD_COLUMNS).eq('status', 'done')
  if (text) query = query.ilike('search_text', `%${escapeLike(text)}%`)
  const { data, error } = await query.order('updated_at', { ascending: false }).limit(200)
  if (error) throw error
  return (data ?? []) as SongCard[]
}

/** 目前使用者的收藏歌曲（僅已完成），最近收藏的在前。 */
export async function listFavorites(): Promise<SongCard[]> {
  const uid = await currentUserId()
  const { data, error } = await supabase
    .from('favorites')
    .select('created_at, songs!inner(id, title, artist, youtube_id, status)')
    .eq('user_id', uid)
    .eq('songs.status', 'done')
    .order('created_at', { ascending: false })
  if (error) throw error
  const rows = (data ?? []) as unknown as { songs: (SongCard & { status?: string }) | null }[]
  return rows
    .filter((r) => r.songs)
    .map(({ songs }) => ({ id: songs!.id, title: songs!.title, artist: songs!.artist, youtube_id: songs!.youtube_id }))
}

/** 目前使用者所有收藏的歌曲 id（單次查詢，供愛心狀態使用）。 */
export async function listFavoriteIds(): Promise<string[]> {
  const uid = await currentUserId()
  const { data, error } = await supabase.from('favorites').select('song_id').eq('user_id', uid)
  if (error) throw error
  return ((data ?? []) as { song_id: string }[]).map((r) => r.song_id)
}

/** 加入（on=true）或移除收藏；只動自己的列（RLS 也會再擋一次）。 */
export async function toggleFavorite(songId: string, on: boolean): Promise<void> {
  const uid = await currentUserId()
  const { error } = on
    ? await supabase.from('favorites').insert({ user_id: uid, song_id: songId })
    : await supabase.from('favorites').delete().eq('user_id', uid).eq('song_id', songId)
  if (error) throw error
}
