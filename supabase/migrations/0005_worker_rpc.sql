-- 0005：幫手程式用的 RPC：claim_job()、storage_usage()

-- 領取下一個工作；只有 service_role（家裡主機）能呼叫
create function public.claim_job() returns setof public.jobs
language plpgsql security definer set search_path = '' as $$
declare
  v_today_start timestamptz;
  v_new_today int;
  v_job public.jobs;
begin
  -- 卡在 processing 超過 60 分鐘（幫手程式當掉或重開機）：放回佇列重跑
  update public.songs set status = 'queued'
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
  update public.songs set status = 'processing' where id = v_job.song_id;

  return next v_job;
end;
$$;

revoke all on function public.claim_job() from public, anon, authenticated;
grant execute on function public.claim_job() to service_role;

-- 私人音檔 bucket 的總用量（位元組）；只有管理者能查
create function public.storage_usage() returns bigint
language plpgsql stable security definer set search_path = '' as $$
begin
  if not public.is_admin() then
    raise exception 'permission denied' using errcode = '42501';
  end if;
  return coalesce((select sum((metadata ->> 'size')::bigint)
                     from storage.objects where bucket_id = 'audio'), 0);
end;
$$;

revoke all on function public.storage_usage() from public, anon;
grant execute on function public.storage_usage() to authenticated;
