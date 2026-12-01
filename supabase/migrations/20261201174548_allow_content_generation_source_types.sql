-- Keep ai_analyses source types aligned with the API's stored records.
alter table public.ai_analyses drop constraint if exists ai_analyses_source_type_check;
alter table public.ai_analyses add constraint ai_analyses_source_type_check
check (source_type = any (array[
  'telegram_upload'::text,
  'url'::text,
  'video_analysis'::text,
  'seo_generation'::text,
  'hashtag_description'::text
]));
