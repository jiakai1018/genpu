-- 幫手程式 RPC 測試（pgTAP）：claim_job、storage_usage
begin;
create extension if not exists pgtap with schema extensions;
select plan(22);

insert into auth.users (id, email) values
  ('aaaaaaaa-0000-0000-0000-000000000001', 'a@example.com'),
  ('cccccccc-0000-0000-0000-000000000003', 'admin@example.com');
update public.profiles set is_admin = true
  where user_id = 'cccccccc-0000-0000-0000-000000000003';

-- 權限：一般使用者與 anon 不能呼叫 claim_job
select set_config('request.jwt.claims',
  json_build_object('sub', 'aaaaaaaa-0000-0000-0000-000000000001', 'role', 'authenticated')::text, true);
set local role authenticated;
select throws_ok($$select * from public.claim_job()$$, '42501', null, '一般使用者不能 claim_job');
reset role;
set local role anon;
select throws_ok($$select * from public.claim_job()$$, '42501', null, 'anon 不能 claim_job');
reset role;

-- 先進先出
insert into public.songs (id, youtube_id, title) values
  ('00000000-0000-0000-0000-0000000000a1', 'fifo0000001', 's1'),
  ('00000000-0000-0000-0000-0000000000a2', 'fifo0000002', 's2');
insert into public.jobs (song_id, kind, created_at) values
  ('00000000-0000-0000-0000-0000000000a2', 'new', now() - interval '1 minute'),
  ('00000000-0000-0000-0000-0000000000a1', 'new', now() - interval '2 minutes');

set local role service_role;
select is((select song_id from public.claim_job()),
  '00000000-0000-0000-0000-0000000000a1'::uuid, '先進先出：先拿最舊的');
reset role;
select is((select status::text from public.jobs where song_id = '00000000-0000-0000-0000-0000000000a1'),
  'processing', 'claim 後工作為 processing');
select ok((select started_at is not null from public.jobs where song_id = '00000000-0000-0000-0000-0000000000a1'),
  'claim 後有 started_at');
select is((select status::text from public.songs where id = '00000000-0000-0000-0000-0000000000a1'),
  'processing', 'claim 後歌曲為 processing');
set local role service_role;
select is((select song_id from public.claim_job()),
  '00000000-0000-0000-0000-0000000000a2'::uuid, '第二次拿到下一個');
select is((select count(*)::int from public.claim_job()), 0, '佇列空了回傳 0 筆');
reset role;

-- 全站每日上限：30 個 done 的 new 工作 → new 不被拿，rechord 會
delete from public.jobs;
insert into public.songs (youtube_id, title)
  select 'cap' || lpad(g::text, 8, '0'), 'cap' || g from generate_series(1, 30) g;
insert into public.jobs (song_id, kind, status, started_at, finished_at)
  select id, 'new', 'done', now(), now() from public.songs where youtube_id like 'cap%';
insert into public.jobs (song_id, kind, status, created_at) values
  ('00000000-0000-0000-0000-0000000000a1', 'new', 'queued', now() - interval '10 minutes'),
  ('00000000-0000-0000-0000-0000000000a2', 'rechord', 'queued', now() - interval '5 minutes');
set local role service_role;
select is((select kind::text from public.claim_job()), 'rechord', '額度滿時略過 new、拿 rechord');
select is((select count(*)::int from public.claim_job()), 0, '額度滿時 new 不會被拿走');
reset role;

-- 卡住的工作：61 分鐘重跑、59 分鐘不動
delete from public.jobs;
insert into public.songs (id, youtube_id, title, status) values
  ('00000000-0000-0000-0000-0000000000b1', 'stuck000061', 'stuck61', 'processing'),
  ('00000000-0000-0000-0000-0000000000b2', 'stuck000059', 'stuck59', 'processing');
insert into public.jobs (song_id, kind, status, started_at) values
  ('00000000-0000-0000-0000-0000000000b1', 'rechord', 'processing', now() - interval '61 minutes'),
  ('00000000-0000-0000-0000-0000000000b2', 'rechord', 'processing', now() - interval '59 minutes');
set local role service_role;
select is((select song_id from public.claim_job()),
  '00000000-0000-0000-0000-0000000000b1'::uuid, '卡 61 分鐘的工作被重新拿走');
select is((select count(*)::int from public.claim_job()), 0, '卡 59 分鐘的工作不會被拿走');
reset role;
select is((select status::text from public.jobs where song_id = '00000000-0000-0000-0000-0000000000b2'),
  'processing', '59 分鐘的工作維持 processing');

-- 已有樂譜的歌：被接走或卡住重排都不改 songs.status（0007 的規則：使用者仍看得到舊譜）
delete from public.jobs;
insert into public.songs (id, youtube_id, title, status, sheet) values
  ('00000000-0000-0000-0000-0000000000c1', 'sheet000001', 'has_sheet', 'done', '{"rows": []}');
insert into public.jobs (song_id, kind) values ('00000000-0000-0000-0000-0000000000c1', 'rechord');
set local role service_role;
select is((select song_id from public.claim_job()),
  '00000000-0000-0000-0000-0000000000c1'::uuid, '有樂譜的 rechord 被接走');
reset role;
select is((select status::text from public.songs where id = '00000000-0000-0000-0000-0000000000c1'),
  'done', '有樂譜的歌被接走後仍為 done');

-- 卡住清掃：兩個卡 61 分鐘的工作，只會再接走較舊的那個；另一個的歌曲狀態要正確
delete from public.jobs;
insert into public.songs (id, youtube_id, title, status) values
  ('00000000-0000-0000-0000-0000000000d1', 'stucknew001', 'stuck_new_a', 'processing'),
  ('00000000-0000-0000-0000-0000000000d2', 'stucknew002', 'stuck_new_b', 'processing');
-- 模擬舊版 claim_job 留下的狀態：有樂譜的歌被標成 processing
update public.songs set status = 'processing' where id = '00000000-0000-0000-0000-0000000000c1';
insert into public.jobs (song_id, kind, status, created_at, started_at) values
  ('00000000-0000-0000-0000-0000000000d1', 'new', 'processing', now() - interval '3 hours', now() - interval '61 minutes'),
  ('00000000-0000-0000-0000-0000000000c1', 'rechord', 'processing', now() - interval '2 hours', now() - interval '61 minutes'),
  ('00000000-0000-0000-0000-0000000000d2', 'new', 'processing', now() - interval '1 hours', now() - interval '61 minutes');
set local role service_role;
select is((select song_id from public.claim_job()),
  '00000000-0000-0000-0000-0000000000d1'::uuid, '清掃後先接走最舊的卡住工作');
reset role;
select is((select status::text from public.songs where id = '00000000-0000-0000-0000-0000000000d1'),
  'processing', '沒有樂譜的歌被接走後為 processing');
select is((select status::text from public.songs where id = '00000000-0000-0000-0000-0000000000d2'),
  'queued', '卡住工作被放回佇列：沒有樂譜的歌還原成 queued');
select is((select status::text from public.songs where id = '00000000-0000-0000-0000-0000000000c1'),
  'done', '卡住工作被放回佇列：有樂譜的歌不會變 queued，恢復成 done');
select is((select status::text from public.jobs where song_id = '00000000-0000-0000-0000-0000000000c1'),
  'queued', '卡住的 rechord 工作被放回 queued');

-- storage_usage
insert into storage.buckets (id, name) values ('other', 'other');
insert into storage.objects (bucket_id, name, metadata) values
  ('audio', 'u/a.mp3', '{"size": 100}'),
  ('audio', 'u/b.mp3', '{"size": 200}'),
  ('other', 'x.bin', '{"size": 999}');
select set_config('request.jwt.claims',
  json_build_object('sub', 'cccccccc-0000-0000-0000-000000000003', 'role', 'authenticated')::text, true);
set local role authenticated;
select is((select public.storage_usage()), 300::bigint, '管理者取得 audio 用量總和');
reset role;
select set_config('request.jwt.claims',
  json_build_object('sub', 'aaaaaaaa-0000-0000-0000-000000000001', 'role', 'authenticated')::text, true);
set local role authenticated;
select throws_ok($$select public.storage_usage()$$, '42501', null, '非管理者不能呼叫 storage_usage');
reset role;

select * from finish();
rollback;
