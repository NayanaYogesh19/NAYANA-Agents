-- Run once in the Supabase SQL editor.
-- Row level security is on with no policies: only the server's service-role key can read or write.

create table if not exists knowledge_records (
  client_slug text not null,
  record_id   text not null,
  version     int  not null default 1,
  is_current  boolean not null default true,
  active      boolean not null default true,
  authority   text,
  record      jsonb not null,
  updated_at  timestamptz not null default now(),
  primary key (client_slug, record_id, version)   -- old versions are kept
);

create table if not exists knowledge_documents (
  client_slug text not null,
  name        text not null,                       -- sources, references, open-questions
  content     jsonb not null,
  updated_at  timestamptz not null default now(),
  primary key (client_slug, name)
);

create table if not exists reviews (
  session_id  text not null,
  version     int  not null,
  client_slug text not null,
  file_name   text,
  sha256      text,
  verdict     text,
  result      jsonb not null,
  created_at  timestamptz not null default now(),
  primary key (session_id, version)
);

alter table knowledge_records   enable row level security;
alter table knowledge_documents enable row level security;
alter table reviews             enable row level security;
