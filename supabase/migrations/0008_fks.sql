-- 0008：favorites、reports 補上外鍵
-- 為什麼：PostgREST 要有外鍵才能內嵌（例如 favorites?select=songs!inner(...)），
-- 沒有的話正式環境回 PGRST200；也讓刪除歌曲或使用者時一併清掉相關列。
-- reports.user_id 是 NOT NULL，所以使用者被刪除時用 cascade（set null 會違反約束）。

alter table public.favorites
  add constraint favorites_song_id_fkey
    foreign key (song_id) references public.songs (id) on delete cascade,
  add constraint favorites_user_id_fkey
    foreign key (user_id) references auth.users (id) on delete cascade;

alter table public.reports
  add constraint reports_song_id_fkey
    foreign key (song_id) references public.songs (id) on delete cascade,
  add constraint reports_user_id_fkey
    foreign key (user_id) references auth.users (id) on delete cascade;

-- 外鍵欄位的索引（主鍵已涵蓋 favorites.user_id 開頭的查詢）
create index if not exists favorites_song_id_idx on public.favorites (song_id);
create index if not exists reports_song_id_idx on public.reports (song_id);
create index if not exists reports_user_id_idx on public.reports (user_id);
