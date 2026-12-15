-- 0009：claim_job() 不再讓已有樂譜的歌消失
-- 0007 的規則：已有樂譜的歌在重新辨識／對齊／重跑期間維持 done，使用者仍看得到舊譜。
-- 舊版 claim_job 對所有被接走的工作都把歌曲設為 processing，卡住清掃又設回 queued，
-- 讓曲庫（只列 done）暫時看不到這首歌。這裡只在歌曲沒有樂譜時才改 songs.status。

create or replace function public.claim_job() returns setof public.jobs
language plpgsql security definer set search_path = '' as $$
declare
  v_today_start timestamptz;
  v_new_today int;
  v_job public.jobs;
begin
  -- 卡在 processing 超過 60 分鐘（幫手程式當掉或重開機）：放回佇列重跑。
  -- 沒有樂譜的歌改回 queued；有樂譜但被舊版設成 processing 的歌恢復成 done。
  update public.songs
    set status = case when sheet is null then 'queued'::public.song_status
                      else 'done'::public.song_status end
    where status = 'processing'
      and id in (select song_id from public.jobs
                   where status = 'processing'
                     and started_at < now() - interval '60 minutes');
  update public.jobs set status = 'queued'
    where status = 'processing' and started_at < now() - interval '60 minutes';

  -- 「今天」以台灣時間計算；全站每日上限只計 new 工作（processing + done）
  v_today_start := date_trunc('day', now() at time zone 'Asia/Taipei') at time zone 'Asia/Taipei';
  select count(*) into v_new_today from public.jobs
    where kind = 'new' and status in ('processing', 'done')
      and coalesce(started_at, created_at) >= v_today_start;

  -- 先進先出；skip locked 讓同時領取的人不會拿到同一個工作
  select * into v_job from public.jobs
    where status = 'queued' and (kind <> 'new' or v_new_today < 30)
    order by created_at, id
    limit 1
    for update skip locked;

  if v_job.id is null then
    return;
  end if;

  update public.jobs set status = 'processing', started_at = now()
    where id = v_job.id
    returning * into v_job;
  -- 只有還沒有樂譜的歌才標成 processing
  update public.songs set status = 'processing'
    where id = v_job.song_id and sheet is null;

  return next v_job;
end;
$$;

revoke all on function public.claim_job() from public, anon, authenticated;
grant execute on function public.claim_job() to service_role;
