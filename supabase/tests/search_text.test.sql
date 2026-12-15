-- songs.search_text 隨歌名、歌手更新的 trigger 測試（pgTAP）
-- 格式與 sheet_builder.search_text_of 相同：歌名\n歌手\n歌詞行…
begin;
create extension if not exists pgtap with schema extensions;
select plan(7);

insert into public.songs (id, youtube_id, title, artist, search_text) values
  ('00000000-0000-0000-0000-0000000000e1', 'searchtxt01', '舊歌名', '舊歌手', E'舊歌名\n舊歌手\n第一行歌詞\n第二行歌詞'),
  ('00000000-0000-0000-0000-0000000000e2', 'searchtxt02', '空的', '', ''),
  ('00000000-0000-0000-0000-0000000000e3', 'searchtxt03', '只有名', '人', E'只有名\n人');

update public.songs set title = '新歌名' where id = '00000000-0000-0000-0000-0000000000e1';
select is((select search_text from public.songs where id = '00000000-0000-0000-0000-0000000000e1'),
  E'新歌名\n舊歌手\n第一行歌詞\n第二行歌詞', '改歌名：開頭換成新歌名，歌詞保留');

update public.songs set artist = '新歌手' where id = '00000000-0000-0000-0000-0000000000e1';
select is((select search_text from public.songs where id = '00000000-0000-0000-0000-0000000000e1'),
  E'新歌名\n新歌手\n第一行歌詞\n第二行歌詞', '改歌手：第二段換成新歌手，歌詞保留');

-- 歌名歌手沒變：只改 yt_offset 時 search_text 不動
update public.songs set search_text = E'新歌名\n新歌手\n手動', yt_offset = 1
  where id = '00000000-0000-0000-0000-0000000000e1';
update public.songs set title = '新歌名', yt_offset = 2 where id = '00000000-0000-0000-0000-0000000000e1';
select is((select search_text from public.songs where id = '00000000-0000-0000-0000-0000000000e1'),
  E'新歌名\n新歌手\n手動', '歌名歌手沒變時不重算');

-- search_text 為空也不出錯
select lives_ok($$update public.songs set title = '有名字了' where id = '00000000-0000-0000-0000-0000000000e2'$$,
  'search_text 為空時改名不出錯');
select is((select search_text from public.songs where id = '00000000-0000-0000-0000-0000000000e2'),
  E'有名字了\n', '空的 search_text 改名後為「歌名\\n歌手」');

-- 沒有歌詞的歌（只有兩段）
update public.songs set artist = '新人' where id = '00000000-0000-0000-0000-0000000000e3';
select is((select search_text from public.songs where id = '00000000-0000-0000-0000-0000000000e3'),
  E'只有名\n新人', '沒有歌詞時只有歌名與歌手');

-- 管理者透過 API 改名（不能直接寫 search_text）也會更新
insert into auth.users (id, email) values ('cccccccc-0000-0000-0000-000000000003', 'admin@example.com');
update public.profiles set is_admin = true where user_id = 'cccccccc-0000-0000-0000-000000000003';
select set_config('request.jwt.claims',
  '{"sub":"cccccccc-0000-0000-0000-000000000003","role":"authenticated"}', true);
set local role authenticated;
update public.songs set title = '管理者改的' where id = '00000000-0000-0000-0000-0000000000e1';
reset role;
select is((select search_text from public.songs where id = '00000000-0000-0000-0000-0000000000e1'),
  E'管理者改的\n新歌手\n手動', '管理者改名後 search_text 跟著更新');

select * from finish();
rollback;
