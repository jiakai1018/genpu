-- 0007：request_job()，管理者要求重新辨識和弦、重新對齊歌詞或整首重跑
-- 為什麼用 RPC：0002 已撤銷管理者對 songs.status 的寫入，前端無法自行把歌曲設回 queued；
-- 同時在函式內擋掉重複排隊。

create function public.request_job(
  p_song_id uuid,
  p_kind public.job_kind,
  p_params jsonb default '{}'
) returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  v_job_id bigint;
  v_has_sheet boolean;
begin
  if not public.is_admin() then
    raise exception 'permission denied' using errcode = '42501';
  end if;

  if p_kind not in ('rechord', 'realign', 'reprocess') then
    raise exception 'invalid_kind' using errcode = 'P0001';
  end if;

  if p_params is null or jsonb_typeof(p_params) <> 'object' then
    raise exception 'invalid_params' using errcode = 'P0001';
  end if;
  if p_kind = 'rechord' then
    if p_params ->> 'method' is null or p_params ->> 'method' not in ('deep', 'template')
       or jsonb_typeof(p_params -> 'use_vote') is distinct from 'boolean' then
      raise exception 'invalid_params' using errcode = 'P0001';
    end if;
  elsif p_kind = 'realign' then
    if jsonb_typeof(p_params -> 'lyrics') is distinct from 'string'
       or p_params ->> 'model_size' is null
       or p_params ->> 'model_size' not in ('small', 'medium', 'large-v3') then
      raise exception 'invalid_params' using errcode = 'P0001';
    end if;
  end if;

  -- 鎖住該歌曲的列，避免兩個管理者同時排進重複工作
  select (sheet is not null) into v_has_sheet
    from public.songs where id = p_song_id for update;
  if not found then
    raise exception 'song_not_found' using errcode = 'P0001';
  end if;

  if exists (select 1 from public.jobs
              where song_id = p_song_id and status in ('queued', 'processing')) then
    raise exception 'already_pending' using errcode = 'P0001';
  end if;

  insert into public.jobs (song_id, kind, params, requested_by)
    values (p_song_id, p_kind, p_params, auth.uid())
    returning id into v_job_id;

  -- 已有譜面的歌曲維持 done，使用者仍看得到舊譜；沒有譜面才標成排隊中
  if not v_has_sheet then
    update public.songs set status = 'queued' where id = p_song_id;
  end if;

  return v_job_id;
end;
$$;

revoke all on function public.request_job(uuid, public.job_kind, jsonb) from public, anon;
grant execute on function public.request_job(uuid, public.job_kind, jsonb) to authenticated;
