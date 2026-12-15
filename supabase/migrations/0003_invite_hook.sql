-- 只限邀請：註冊前檢查 email 是否在 invites 名單內
-- 名單內回傳 '{}'，名單外回傳 403 與提示訊息
-- security definer：invites 的 RLS 只開放管理者，auth 服務要靠函式擁有者的權限讀取
create function public.hook_before_user_created(event jsonb)
returns jsonb
language plpgsql
security definer
-- citext 的比對運算子在 extensions schema，search_path 要包含它才會不分大小寫
set search_path = public, extensions, pg_temp
as $$
begin
  -- invites.email 是 citext，比對不分大小寫
  if exists (
    select 1 from invites
    where email = (event -> 'user' ->> 'email')::citext
  ) then
    return '{}'::jsonb;
  end if;

  return jsonb_build_object('error', jsonb_build_object(
    'http_code', 403,
    'message', '這個網站只開放受邀的朋友'
  ));
end;
$$;

-- 只讓 auth 服務執行
revoke execute on function public.hook_before_user_created(jsonb) from public, anon, authenticated;
grant execute on function public.hook_before_user_created(jsonb) to supabase_auth_admin;
