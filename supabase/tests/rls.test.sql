-- RLS 權限測試（pgTAP）：以 set local role 搭配 request.jwt.claims 模擬各種角色
begin;
create extension if not exists pgtap with schema extensions;
select plan(26);

-- 測試資料（以 postgres 身分建立）
insert into auth.users (id, email) values
  ('aaaaaaaa-0000-0000-0000-000000000001', 'a@example.com'),
  ('bbbbbbbb-0000-0000-0000-000000000002', 'b@example.com'),
  ('cccccccc-0000-0000-0000-000000000003', 'admin@example.com');
update public.profiles set is_admin = true
  where user_id = 'cccccccc-0000-0000-0000-000000000003';

insert into public.songs (id, youtube_id, title, artist) values
  ('dddddddd-0000-0000-0000-000000000001', 'dQw4w9WgXcQ', '歌一', '歌手');
insert into public.favorites (user_id, song_id) values
  ('bbbbbbbb-0000-0000-0000-000000000002', 'dddddddd-0000-0000-0000-000000000001');
insert into public.reports (song_id, user_id, type) values
  ('dddddddd-0000-0000-0000-000000000001', 'bbbbbbbb-0000-0000-0000-000000000002', 'chords');
insert into public.invites (email) values ('friend@example.com');
insert into storage.objects (bucket_id, name)
  values ('audio', 'dddddddd-0000-0000-0000-000000000001.m4a');

-- 輔助函式：執行 DML 並回傳影響筆數（測試結束會 rollback）
create function public.test_rows_affected(q text) returns int
language plpgsql as $$
declare n int;
begin
  execute q;
  get diagnostics n = row_count;
  return n;
end;
$$;
grant execute on function public.test_rows_affected(text) to anon, authenticated;

-- ===== anon =====
set local role anon;
select is((select count(*)::int from public.songs), 0, 'anon 讀不到 songs');
select is((select count(*)::int from storage.objects where bucket_id = 'audio'), 0, 'anon 讀不到音檔');

-- ===== 一般使用者 A =====
set local role authenticated;
select set_config('request.jwt.claims',
  '{"sub":"aaaaaaaa-0000-0000-0000-000000000001","role":"authenticated"}', true);

select is((select count(*)::int from public.songs), 1, 'A 能讀 songs');
select throws_ok(
  $$insert into public.songs (title) values ('偷加')$$,
  '42501', null, 'A 不能 insert songs');
select throws_ok(
  $$insert into public.jobs (song_id, kind) values ('dddddddd-0000-0000-0000-000000000001', 'new')$$,
  '42501', null, 'A 不能 insert jobs');
select is(
  public.test_rows_affected($q$update public.songs set title = '改名'$q$), 0, 'A update songs 影響 0 筆');

select lives_ok(
  $$insert into public.favorites (user_id, song_id)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'dddddddd-0000-0000-0000-000000000001')$$,
  'A 能新增自己的 favorites');
select is((select count(*)::int from public.favorites), 1, 'A 只看得到自己的 favorites');
select throws_ok(
  $$insert into public.favorites (user_id, song_id)
    values ('bbbbbbbb-0000-0000-0000-000000000002', 'dddddddd-0000-0000-0000-000000000001')$$,
  '42501', null, 'A 不能替 B 新增 favorites');
select is(
  public.test_rows_affected($q$delete from public.favorites where user_id = 'bbbbbbbb-0000-0000-0000-000000000002'$q$),
  0, 'A 無法刪除 B 的 favorites');
select is(
  public.test_rows_affected($q$delete from public.favorites where user_id = 'aaaaaaaa-0000-0000-0000-000000000001'$q$),
  1, 'A 能刪除自己的 favorites');

select lives_ok(
  $$insert into public.reports (song_id, user_id, type)
    values ('dddddddd-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001', 'timing')$$,
  'A 能新增自己的 reports');
select throws_ok(
  $$insert into public.reports (song_id, user_id, type, status)
    values ('dddddddd-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001', 'timing', 'resolved')$$,
  '42501', null, 'A 不能新增已解決的 reports');
select is((select count(*)::int from public.reports), 1, 'A 讀不到別人的 reports');

select is((select count(*)::int from public.invites), 0, 'A 讀不到 invites');
select throws_ok(
  $$insert into public.invites (email) values ('x@example.com')$$,
  '42501', null, 'A 不能寫 invites');

-- 不能把自己升為管理者
select throws_ok(
  $$update public.profiles set is_admin = true where user_id = 'aaaaaaaa-0000-0000-0000-000000000001'$$,
  '42501', null, 'A 不能更新 profiles.is_admin');
select lives_ok(
  $$update public.profiles set display_name = '小明' where user_id = 'aaaaaaaa-0000-0000-0000-000000000001'$$,
  'A 能改自己的 display_name');

-- Storage
select is((select count(*)::int from storage.objects where bucket_id = 'audio'), 1, '登入者能讀音檔');
select throws_ok(
  $$insert into storage.objects (bucket_id, name) values ('audio', 'hack.m4a')$$,
  '42501', null, '登入者不能透過 API 寫入音檔');

-- ===== 管理者 =====
select set_config('request.jwt.claims',
  '{"sub":"cccccccc-0000-0000-0000-000000000003","role":"authenticated"}', true);

select throws_ok(
  $$insert into public.jobs (song_id, kind) values ('dddddddd-0000-0000-0000-000000000001', 'rechord')$$,
  '42501', null, '管理者也不能直接 insert jobs');
select ok(
  public.request_job('dddddddd-0000-0000-0000-000000000001', 'reprocess') is not null,
  '管理者透過 request_job 排工作');
select lives_ok(
  $$update public.songs set youtube_id = 'abcdefghijk', yt_offset = 1.5, title = '新名', artist = '新歌手'$$,
  '管理者能 update songs 的指定欄位');
select throws_ok(
  $$update public.songs set status = 'done'$$,
  '42501', null, '管理者不能直接改 songs.status');
select is((select count(*)::int from public.reports), 2, '管理者讀得到全部 reports');
select lives_ok(
  $$insert into public.invites (email) values ('new@example.com')$$,
  '管理者能寫 invites');

select * from finish();
rollback;
