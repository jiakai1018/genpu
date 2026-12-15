-- 0001：資料表、enum、索引、trigger

create extension if not exists citext with schema extensions;
create extension if not exists pg_trgm with schema extensions;

create type public.song_status as enum ('queued', 'processing', 'done', 'failed');
create type public.job_kind as enum ('new', 'rechord', 'realign', 'reprocess');
create type public.job_status as enum ('queued', 'processing', 'done', 'failed');
create type public.report_type as enum ('timing', 'chords', 'lyrics', 'other');

-- 使用者資料，與 auth.users 一對一
create table public.profiles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  display_name text,
  is_admin boolean not null default false
);

-- 邀請名單：只有名單內的 email 可以註冊
create table public.invites (
  email extensions.citext primary key,
  invited_at timestamptz not null default now()
);

-- 共用曲庫；youtube_id 可為空值，非空時不可重複
create table public.songs (
  id uuid primary key default gen_random_uuid(),
  youtube_id text unique,
  title text not null,
  artist text not null default '',
  duration_s int,
  yt_offset real not null default 0,
  status public.song_status not null default 'queued',
  error text,
  sheet jsonb,
  search_text text not null default '',
  audio_path text,
  submitted_by uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 轉譜工作佇列
create table public.jobs (
  id bigserial primary key,
  song_id uuid not null references public.songs (id) on delete cascade,
  kind public.job_kind not null,
  params jsonb not null default '{}',
  status public.job_status not null default 'queued',
  progress text,
  error text,
  requested_by uuid,
  created_at timestamptz not null default now(),
  started_at timestamptz,
  finished_at timestamptz
);

create table public.favorites (
  user_id uuid not null,
  song_id uuid not null,
  created_at timestamptz not null default now(),
  primary key (user_id, song_id)
);

-- 使用者回報（時間、和弦、歌詞有誤等）
create table public.reports (
  id bigserial primary key,
  song_id uuid not null,
  user_id uuid not null,
  type public.report_type not null,
  note text,
  status text not null default 'open' check (status in ('open', 'resolved')),
  created_at timestamptz not null default now()
);

create index jobs_status_created_idx on public.jobs (status, created_at);
create index songs_search_text_trgm_idx
  on public.songs using gin (search_text extensions.gin_trgm_ops);

-- 自動維護 updated_at
create function public.set_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

create trigger songs_set_updated_at
  before update on public.songs
  for each row execute function public.set_updated_at();

-- 新使用者建立時自動新增 profiles
create function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (user_id) values (new.id);
  return new;
end;
$$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();
