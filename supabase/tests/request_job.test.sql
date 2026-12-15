-- request_job() 測試（pgTAP）：管理者要求重新辨識、重新對齊、重跑
begin;
create extension if not exists pgtap with schema extensions;
select plan(18);

insert into auth.users (id, email) values
  ('aaaaaaaa-0000-0000-0000-000000000001', 'a@example.com'),
  ('cccccccc-0000-0000-0000-000000000003', 'admin@example.com');
update public.profiles set is_admin = true
  where user_id = 'cccccccc-0000-0000-0000-000000000003';

-- s1 有譜面（done）、s2 沒有譜面（failed）、s3 已有排隊中的工作
insert into public.songs (id, youtube_id, title, status, sheet) values
  ('00000000-0000-0000-0000-0000000000b1', 'req00000001', 's1', 'done', '{"x":1}'::jsonb);
insert into public.songs (id, youtube_id, title, status) values
  ('00000000-0000-0000-0000-0000000000b2', 'req00000002', 's2', 'failed'),
  ('00000000-0000-0000-0000-0000000000b3', 'req00000003', 's3', 'queued');
insert into public.jobs (song_id, kind, status) values
  ('00000000-0000-0000-0000-0000000000b3', 'new', 'queued');
insert into public.songs (id, youtube_id, title, status, sheet) values
  ('00000000-0000-0000-0000-0000000000b4', 'req00000004', 's4', 'done', '{"x":1}'::jsonb);

-- anon 與一般使用者被拒絕
set local role anon;
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'rechord', '{}')$$,
  '42501', null, 'anon 不能呼叫 request_job');
reset role;

select set_config('request.jwt.claims',
  json_build_object('sub', 'aaaaaaaa-0000-0000-0000-000000000001', 'role', 'authenticated')::text, true);
set local role authenticated;
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'rechord', '{}')$$,
  '42501', null, '一般使用者不能呼叫 request_job');
reset role;

-- 管理者
select set_config('request.jwt.claims',
  json_build_object('sub', 'cccccccc-0000-0000-0000-000000000003', 'role', 'authenticated')::text, true);
set local role authenticated;

select lives_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'rechord',
      '{"method":"deep","use_vote":true}')$$,
  'rechord 合法參數可建立工作');
select is(
  (select requested_by from public.jobs where song_id = '00000000-0000-0000-0000-0000000000b1' and kind = 'rechord'),
  'cccccccc-0000-0000-0000-000000000003'::uuid, 'requested_by 是呼叫者');
select is((select status::text from public.songs where id = '00000000-0000-0000-0000-0000000000b1'),
  'done', '已有譜面的歌曲維持 done');

-- 該歌已有排隊中的工作 → already_pending
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'realign', '{"lyrics":"","model_size":"medium"}')$$,
  'P0001', 'already_pending', '已有排隊工作時拒絕重複');

-- 沒有譜面的歌曲 → 狀態改為 queued
select lives_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b2', 'reprocess')$$,
  'reprocess 不帶參數可建立工作');
select is((select status::text from public.songs where id = '00000000-0000-0000-0000-0000000000b2'),
  'queued', '沒有譜面的歌曲改為 queued');
select is(
  (select count(*)::int from public.jobs where song_id = '00000000-0000-0000-0000-0000000000b2'), 1,
  '建立一筆工作');

-- 回傳工作 id
select is(
  (select public.request_job('00000000-0000-0000-0000-0000000000b4', 'realign', '{"lyrics":"a","model_size":"small"}'))
    is null, false, '回傳工作 id');

-- 參數驗證（先把 b1 的工作標成完成以免被 already_pending 擋住）
reset role;
update public.jobs set status = 'done';
select set_config('request.jwt.claims',
  json_build_object('sub', 'cccccccc-0000-0000-0000-000000000003', 'role', 'authenticated')::text, true);
set local role authenticated;

select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'new', '{}')$$,
  'P0001', 'invalid_kind', 'new 不能由此建立');
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'rechord', '{"method":"x","use_vote":true}')$$,
  'P0001', 'invalid_params', 'rechord method 不合法');
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'rechord', '{"method":"deep","use_vote":"yes"}')$$,
  'P0001', 'invalid_params', 'rechord use_vote 不是布林');
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'realign', '{"lyrics":"a","model_size":"huge"}')$$,
  'P0001', 'invalid_params', 'realign model_size 不合法');
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'realign', '{"lyrics":1,"model_size":"small"}')$$,
  'P0001', 'invalid_params', 'realign lyrics 不是字串');
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'rechord', null)$$,
  'P0001', 'invalid_params', 'params 為 null 不合法');
select throws_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000ff', 'rechord', '{"method":"deep","use_vote":false}')$$,
  'P0001', 'song_not_found', '找不到歌曲');
select lives_ok(
  $$select public.request_job('00000000-0000-0000-0000-0000000000b1', 'realign', '{"lyrics":"","model_size":"large-v3"}')$$,
  'realign large-v3 合法');

select * from finish();
rollback;
