-- 0010：管理者改歌名／歌手時，自動更新 songs.search_text
-- search_text 不在管理者可寫的欄位內，前端無法自己更新；改由 trigger 重算。
-- 格式與 sheet_builder.search_text_of 相同：歌名、歌手、各行歌詞以換行相接；
-- 這裡只換掉前兩段，第三段以後（歌詞）原樣保留。

create function public.songs_refresh_search_text() returns trigger
language plpgsql set search_path = '' as $$
declare
  v_lines text[];
begin
  v_lines := string_to_array(coalesce(new.search_text, ''), E'\n');
  new.search_text := array_to_string(
    array[coalesce(new.title, ''), coalesce(new.artist, '')]
      || coalesce(v_lines[3:], array[]::text[]),
    E'\n');
  return new;
end;
$$;

revoke all on function public.songs_refresh_search_text() from public, anon, authenticated;

create trigger songs_refresh_search_text
  before update of title, artist on public.songs
  for each row
  when (old.title is distinct from new.title or old.artist is distinct from new.artist)
  execute function public.songs_refresh_search_text();
