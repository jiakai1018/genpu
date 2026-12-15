-- submit_song 測試（pgTAP）
begin;
create extension if not exists pgtap with schema extensions;
select plan(19);

insert into auth.users (id, email) values
  ('aaaaaaaa-0000-0000-0000-000000000001', 'a@example.com'),
  ('bbbbbbbb-0000-0000-0000-000000000002', 'b@example.com'),
  ('cccccccc-0000-0000-0000-000000000003', 'admin@example.com');
update public.profiles set is_admin = true
  where user_id = 'cccccccc-0000-0000-0000-000000000003';

-- 以指定使用者身分執行
create function public.test_as(uid text) returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated')::text, true);
  set local role authenticated;
end;
$$;
grant execute on function public.test_as(text) to authenticated;
create function public.test_id(n int) returns text language sql as
  $$ select 'vid' || lpad(n::text, 8, '0') $$;
grant execute on function public.test_id(int) to authenticated;

-- 送出後立刻把工作標為 done（避開排隊上限）
create function public.test_submit_done(yt text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  perform public.submit_song(yt);
  update public.jobs set status = 'done';
end;
$$;
grant execute on function public.test_submit_done(text) to authenticated;

-- 權限：anon 不能執行
set local role anon;
select throws_ok($$select public.submit_song('abcdefghijk')$$, '42501', null, 'anon 不能執行');
reset role;

select public.test_as('aaaaaaaa-0000-0000-0000-000000000001');

select throws_ok($$select public.submit_song('abc')$$, 'P0001', 'invalid_id', '格式錯誤 -> invalid_id');

select is((public.submit_song('dQw4w9WgXcQ', '歌名', '歌手')->>'result'), 'queued', '新 ID -> queued');
select is((select count(*)::int from public.songs where youtube_id = 'dQw4w9WgXcQ' and status = 'queued'
           and title = '歌名'), 1, '建立 1 首 queued 歌');
select is((select count(*)::int from public.jobs j join public.songs s on s.id = j.song_id
           where s.youtube_id = 'dQw4w9WgXcQ' and j.kind = 'new'
             and j.params = '{"title_hint":"歌名","artist_hint":"歌手"}'), 1, '建立 1 個 new 工作');

-- queued 再送 -> exists，同 song_id，不新增工作
select is((public.submit_song('dQw4w9WgXcQ')->>'result'), 'exists', 'queued 再送 -> exists');
select is((select count(*)::int from public.jobs), 1, 'exists 不新增工作');

-- done 再送 -> exists
reset role;
update public.jobs set status = 'done';
update public.songs set status = 'done' where youtube_id = 'dQw4w9WgXcQ';
select public.test_as('aaaaaaaa-0000-0000-0000-000000000001');
select is((public.submit_song('dQw4w9WgXcQ')->>'result'), 'exists', 'done 再送 -> exists');

-- failed 再送 -> requeued
reset role;
update public.songs set status = 'failed', error = 'boom' where youtube_id = 'dQw4w9WgXcQ';
select public.test_as('bbbbbbbb-0000-0000-0000-000000000002');
select is((public.submit_song('dQw4w9WgXcQ')->>'result'), 'requeued', 'failed 再送 -> requeued');
reset role;
select is((select count(*)::int from public.jobs where kind = 'new' and status = 'queued'), 1, 'requeue 新增 new 工作');
select is((select status::text || coalesce(error, '-') from public.songs where youtube_id = 'dQw4w9WgXcQ'),
          'queued-', 'song 回到 queued、error 清空');
select is((select count(*)::int from public.jobs where requested_by = 'bbbbbbbb-0000-0000-0000-000000000002'), 1,
          'requeue 計入送出者額度');

-- 每日上限：A 已有 1 個今日 new 工作 (dQw4...)，再送 4 首後第 6 首被擋
update public.jobs set status = 'done';
select public.test_as('aaaaaaaa-0000-0000-0000-000000000001');
select public.test_submit_done(public.test_id(i)) from generate_series(1, 4) i;
reset role;
update public.jobs set status = 'done';
select public.test_as('aaaaaaaa-0000-0000-0000-000000000001');
select throws_ok($$select public.submit_song(public.test_id(5))$$, 'P0001', 'daily_limit', '第 6 首 -> daily_limit');

-- 改成台灣時間前一天 23:59 後可再送
reset role;
update public.jobs set created_at =
  (date_trunc('day', now() at time zone 'Asia/Taipei') - interval '1 minute') at time zone 'Asia/Taipei'
  where requested_by = 'aaaaaaaa-0000-0000-0000-000000000001';
select public.test_as('aaaaaaaa-0000-0000-0000-000000000001');
select is((public.submit_song(public.test_id(5))->>'result'), 'queued', '前一天的工作不計入今日額度');

-- 排隊上限：B 目前有 0 個 pending，送 3 首後第 4 首被擋
reset role;
update public.jobs set status = 'done';
select public.test_as('bbbbbbbb-0000-0000-0000-000000000002');
select public.submit_song(public.test_id(i)) from generate_series(11, 13) i;
select throws_ok($$select public.submit_song(public.test_id(14))$$, 'P0001', 'pending_limit', '第 4 個排隊 -> pending_limit');

-- 管理者不受額度限制
select public.test_as('cccccccc-0000-0000-0000-000000000003');
select public.test_submit_done(public.test_id(i)) from generate_series(21, 25) i;
select is((public.submit_song(public.test_id(26))->>'result'), 'queued', '管理者第 6 首仍 queued');

-- 競態：同一新 ID 的兩次插入（模擬另一人已先插入），on conflict 後只有 1 首歌、1 個工作
reset role;
insert into public.songs (youtube_id, title) values ('RACEraceRAC', 'x');
select public.test_as('aaaaaaaa-0000-0000-0000-000000000001');
select is((public.submit_song('RACEraceRAC')->>'result') || (select count(*)::text from public.songs where youtube_id = 'RACEraceRAC')
          || (select count(*)::text from public.jobs j join public.songs s on s.id = j.song_id where s.youtube_id = 'RACEraceRAC'),
          'exists10', '衝突後 exists，仍 1 首歌 0 個新工作');

-- 歌曲是 failed 但已有排隊中的工作（例如管理者剛要求重跑）：回 exists，不重複排工作
reset role;
insert into public.songs (id, youtube_id, title, status) values
  ('00000000-0000-0000-0000-0000000000f1', 'PENDpendPEN', 'x', 'failed');
insert into public.jobs (song_id, kind, status) values
  ('00000000-0000-0000-0000-0000000000f1', 'reprocess', 'queued');
select public.test_as('cccccccc-0000-0000-0000-000000000003');
select is((public.submit_song('PENDpendPEN')->>'result'), 'exists', 'failed 但有待處理工作 -> exists');
reset role;
select is((select count(*)::int from public.jobs where song_id = '00000000-0000-0000-0000-0000000000f1'), 1,
          '不新增重複工作');

select * from finish();
rollback;
