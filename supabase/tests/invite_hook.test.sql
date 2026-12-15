-- 邀請名單註冊攔截測試（pgTAP）
begin;
create extension if not exists pgtap with schema extensions;
select plan(5);

insert into public.invites (email) values ('Friend@Example.com');

select is(
  public.hook_before_user_created('{"user":{"email":"friend@example.com"}}'::jsonb),
  '{}'::jsonb,
  '名單內的 email（不分大小寫）可註冊'
);

select is(
  public.hook_before_user_created('{"user":{"email":"stranger@example.com"}}'::jsonb)
    -> 'error' ->> 'message',
  '這個網站只開放受邀的朋友',
  '名單外的 email 被拒絕並回傳訊息'
);

select is(
  public.hook_before_user_created('{"user":{"email":"stranger@example.com"}}'::jsonb)
    -> 'error' ->> 'http_code',
  '403',
  '名單外的 email 回傳 403'
);

select ok(
  has_function_privilege('supabase_auth_admin', 'public.hook_before_user_created(jsonb)', 'execute'),
  'supabase_auth_admin 可執行'
);

select ok(
  not has_function_privilege('authenticated', 'public.hook_before_user_created(jsonb)', 'execute')
  and not has_function_privilege('anon', 'public.hook_before_user_created(jsonb)', 'execute'),
  'anon 與 authenticated 不可執行'
);

select * from finish();
rollback;
