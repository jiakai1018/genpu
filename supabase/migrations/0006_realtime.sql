-- 0006：讓 jobs 的變更透過 Realtime 推送（幫手程式聽 INSERT、前端聽自己的工作進度）

do $$
begin
  if not exists (
    select 1 from pg_publication_tables
    where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'jobs'
  ) then
    alter publication supabase_realtime add table public.jobs;
  end if;
end;
$$;
