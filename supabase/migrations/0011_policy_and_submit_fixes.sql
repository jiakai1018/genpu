-- 0011：RLS 與 submit_song 的小修正
-- 1. reports_insert：使用者只能新增 open 的回報，不能直接送出「已解決」
-- 2. jobs_admin_insert：移除。新增工作只走 submit_song／request_job（會檢查參數、擋重複並同步歌曲狀態）
-- 3. submit_song：已有 queued／processing 的工作時，不論歌曲狀態都回 exists，避免重複工作

drop policy if exists reports_insert on public.reports;
create policy reports_insert on public.reports for insert to authenticated
  with check (user_id = auth.uid() and status = 'open');

drop policy if exists jobs_admin_insert on public.jobs;

create or replace function public.submit_song(
  p_youtube_id text,
  p_title text default null,
  p_artist text default null
) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid uuid := auth.uid();
  v_admin boolean;
  v_song_id uuid;
  v_status public.song_status;
  v_today_start timestamptz;
begin
  if p_youtube_id is null or p_youtube_id !~ '^[A-Za-z0-9_-]{11}$' then
    raise exception 'invalid_id' using errcode = 'P0001';
  end if;
  if v_uid is null then
    raise exception 'not_authenticated' using errcode = '28000';
  end if;

  -- 以 youtube_id 與使用者各加一把交易層級的鎖，避免同時送出造成重複或額度超收
  perform pg_advisory_xact_lock(hashtextextended('submit_song:yt:' || p_youtube_id, 0));
  perform pg_advisory_xact_lock(hashtextextended('submit_song:user:' || v_uid::text, 0));

  select id, status into v_song_id, v_status
    from public.songs where youtube_id = p_youtube_id;

  -- 已存在且不是失敗：直接回傳 exists，不新增工作、不計額度
  if v_song_id is not null and v_status <> 'failed' then
    return jsonb_build_object('result', 'exists', 'song_id', v_song_id);
  end if;

  -- 失敗的歌但已有待處理的工作（例如管理者剛要求重跑）：同樣回 exists，不重複排工作
  if v_song_id is not null and exists (
       select 1 from public.jobs
        where song_id = v_song_id and status in ('queued', 'processing')) then
    return jsonb_build_object('result', 'exists', 'song_id', v_song_id);
  end if;

  v_admin := public.is_admin();
  if not v_admin then
    -- 「今天」以台灣時間計算；只計 new 工作（新增與失敗重試）
    v_today_start := date_trunc('day', now() at time zone 'Asia/Taipei') at time zone 'Asia/Taipei';
    if (select count(*) from public.jobs
          where requested_by = v_uid and kind = 'new'
            and created_at >= v_today_start) >= 5 then
      raise exception 'daily_limit' using errcode = 'P0001';
    end if;
    if (select count(*) from public.jobs
          where requested_by = v_uid and status in ('queued', 'processing')) >= 3 then
      raise exception 'pending_limit' using errcode = 'P0001';
    end if;
  end if;

  -- 失敗的歌：改回排隊並新增工作
  if v_song_id is not null then
    update public.songs set status = 'queued', error = null where id = v_song_id;
    insert into public.jobs (song_id, kind, params, requested_by)
      values (v_song_id, 'new',
              jsonb_build_object('title_hint', p_title, 'artist_hint', p_artist), v_uid);
    return jsonb_build_object('result', 'requeued', 'song_id', v_song_id);
  end if;

  -- 新歌：唯一約束衝突時不報錯，改為重新查詢
  insert into public.songs (youtube_id, title, artist, submitted_by)
    values (p_youtube_id, coalesce(p_title, p_youtube_id), coalesce(p_artist, ''), v_uid)
    on conflict (youtube_id) do nothing
    returning id into v_song_id;

  if v_song_id is null then
    select id into v_song_id from public.songs where youtube_id = p_youtube_id;
    return jsonb_build_object('result', 'exists', 'song_id', v_song_id);
  end if;

  insert into public.jobs (song_id, kind, params, requested_by)
    values (v_song_id, 'new',
            jsonb_build_object('title_hint', p_title, 'artist_hint', p_artist), v_uid);
  return jsonb_build_object('result', 'queued', 'song_id', v_song_id);
end;
$$;

revoke all on function public.submit_song(text, text, text) from public, anon;
grant execute on function public.submit_song(text, text, text) to authenticated;
