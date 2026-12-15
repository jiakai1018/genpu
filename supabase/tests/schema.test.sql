-- 資料表結構測試（pgTAP）
begin;
create extension if not exists pgtap with schema extensions;
select plan(18);

select has_table('public', t, t || ' 表存在')
from unnest(array['profiles','invites','songs','jobs','favorites','reports']) as t;

select col_is_unique('public', 'songs', 'youtube_id', 'songs.youtube_id 有唯一約束');

select lives_ok(
  $$insert into public.songs (title) values ('歌一'), ('歌二')$$,
  '兩首 youtube_id 為 null 的歌可以並存'
);

insert into public.songs (youtube_id, title) values ('dQw4w9WgXcQ', '甲');
select throws_ok(
  $$insert into public.songs (youtube_id, title) values ('dQw4w9WgXcQ', '乙')$$,
  '23505',
  null,
  '重複的 youtube_id 會被拒絕'
);

select is((select count(*)::int from public.profiles), 0, '建立使用者前 profiles 為空');
insert into auth.users (id, email) values ('11111111-1111-1111-1111-111111111111', 'a@example.com');
select is((select count(*)::int from public.profiles), 1, '新增 auth.users 後 profiles 多一筆');
select is(
  (select is_admin from public.profiles where user_id = '11111111-1111-1111-1111-111111111111'),
  false,
  '新使用者預設不是管理者'
);
select has_enum('public', 'job_kind', 'job_kind enum 存在');
select has_enum('public', 'song_status', 'song_status enum 存在');

-- 外鍵：PostgREST 的 favorites→songs、reports→songs 內嵌需要這些 FK
select fk_ok('public', 'favorites', 'song_id', 'public', 'songs', 'id', 'favorites.song_id → songs.id');
select fk_ok('public', 'favorites', 'user_id', 'auth', 'users', 'id', 'favorites.user_id → auth.users.id');
select fk_ok('public', 'reports', 'song_id', 'public', 'songs', 'id', 'reports.song_id → songs.id');
select fk_ok('public', 'reports', 'user_id', 'auth', 'users', 'id', 'reports.user_id → auth.users.id');

select * from finish();
rollback;
