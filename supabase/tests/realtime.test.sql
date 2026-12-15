-- Realtime publication 測試（pgTAP）
begin;
create extension if not exists pgtap with schema extensions;
select plan(2);

select ok(
  exists (select 1 from pg_publication_tables
          where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'jobs'),
  'jobs 在 supabase_realtime publication 內'
);

select ok(
  not exists (select 1 from pg_publication_tables
              where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'songs'),
  'songs 不在 supabase_realtime publication 內'
);

select * from finish();
rollback;
