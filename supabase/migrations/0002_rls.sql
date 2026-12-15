-- 0002：is_admin()、RLS policy、私人音檔 bucket

-- 判斷目前登入者是否為管理者（security definer，繞過 profiles 的 RLS）
create function public.is_admin() returns boolean
language sql stable security definer set search_path = '' as $$
  select coalesce(
    (select is_admin from public.profiles where user_id = auth.uid()),
    false
  );
$$;
revoke all on function public.is_admin() from public, anon;
grant execute on function public.is_admin() to authenticated;

alter table public.profiles enable row level security;
alter table public.invites enable row level security;
alter table public.songs enable row level security;
alter table public.jobs enable row level security;
alter table public.favorites enable row level security;
alter table public.reports enable row level security;

-- 欄位層級保護：使用者只能改自己的 display_name，不能改 is_admin
revoke update on public.profiles from anon, authenticated;
grant update (display_name) on public.profiles to authenticated;
-- 管理者只能更新 songs 的這四個欄位，其餘由 service role 寫入
revoke update on public.songs from anon, authenticated;
grant update (youtube_id, yt_offset, title, artist) on public.songs to authenticated;
-- 其餘資料表一律不開放 API 刪除（除了下面 policy 明確允許的）
revoke insert, delete on public.profiles from anon, authenticated;

-- profiles：讀自己（管理者讀全部）、改自己
create policy profiles_select on public.profiles for select to authenticated
  using (user_id = auth.uid() or public.is_admin());
create policy profiles_update on public.profiles for update to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());

-- invites：只有管理者
create policy invites_admin on public.invites for all to authenticated
  using (public.is_admin()) with check (public.is_admin());

-- songs：登入者可讀；只有管理者可改（新增只能走 service role 或 RPC）
create policy songs_select on public.songs for select to authenticated using (true);
create policy songs_admin_update on public.songs for update to authenticated
  using (public.is_admin()) with check (public.is_admin());

-- jobs：登入者可讀進度；只有管理者可新增
create policy jobs_select on public.jobs for select to authenticated using (true);
create policy jobs_admin_insert on public.jobs for insert to authenticated
  with check (public.is_admin());

-- favorites：只能操作自己的
create policy favorites_select on public.favorites for select to authenticated
  using (user_id = auth.uid());
create policy favorites_insert on public.favorites for insert to authenticated
  with check (user_id = auth.uid());
create policy favorites_delete on public.favorites for delete to authenticated
  using (user_id = auth.uid());

-- reports：自己新增與讀取；管理者讀寫全部
create policy reports_select on public.reports for select to authenticated
  using (user_id = auth.uid() or public.is_admin());
create policy reports_insert on public.reports for insert to authenticated
  with check (user_id = auth.uid());
create policy reports_admin_update on public.reports for update to authenticated
  using (public.is_admin()) with check (public.is_admin());

-- 私人音檔 bucket：物件路徑 <song_id>.m4a，只有 service role 能寫入
insert into storage.buckets (id, name, public)
values ('audio', 'audio', false)
on conflict (id) do update set public = false;

-- storage.objects 已啟用 RLS；只給登入者讀取 audio，不建立任何寫入 policy
create policy audio_authenticated_read on storage.objects for select to authenticated
  using (bucket_id = 'audio');
