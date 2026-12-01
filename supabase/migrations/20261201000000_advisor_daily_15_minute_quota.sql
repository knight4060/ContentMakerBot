create table if not exists public.advisor_daily_usage (
    telegram_id bigint not null,
    usage_date date not null,
    used_seconds integer not null default 0 check (used_seconds >= 0 and used_seconds <= 900),
    session_started_at timestamptz,
    updated_at timestamptz not null default now(),
    primary key (telegram_id, usage_date)
);

alter table public.advisor_daily_usage enable row level security;
revoke all on public.advisor_daily_usage from anon, authenticated;
grant all on public.advisor_daily_usage to service_role;

create or replace function public.advisor_daily_quota_action(
    p_telegram_id bigint,
    p_action text
) returns jsonb
language plpgsql
security invoker
set search_path = public
as $$
declare
    v_now timestamptz := clock_timestamp();
    v_today date := (clock_timestamp() at time zone 'Asia/Tashkent')::date;
    v_day_end timestamptz := (((clock_timestamp() at time zone 'Asia/Tashkent')::date + 1)::timestamp at time zone 'Asia/Tashkent');
    v_used integer;
    v_started timestamptz;
    v_elapsed integer := 0;
    v_remaining integer;
    v_was_active boolean := false;
    v_expires_at bigint;
begin
    if p_action not in ('start', 'stop', 'status') then
        raise exception 'Unsupported advisor quota action';
    end if;

    insert into public.advisor_daily_usage (telegram_id, usage_date)
    values (p_telegram_id, v_today)
    on conflict (telegram_id, usage_date) do nothing;

    select used_seconds, session_started_at
      into v_used, v_started
      from public.advisor_daily_usage
     where telegram_id = p_telegram_id and usage_date = v_today
     for update;

    v_was_active := v_started is not null;
    if v_started is not null then
        v_elapsed := greatest(0, floor(extract(epoch from (least(v_now, v_day_end) - v_started)))::integer);
    end if;

    if p_action = 'stop' then
        v_used := least(900, v_used + v_elapsed);
        v_started := null;
    elsif p_action = 'start' then
        if v_started is null and v_used < 900 and v_now < v_day_end then
            v_started := v_now;
        end if;
    end if;

    v_remaining := greatest(0, 900 - least(900, v_used + case when v_started is not null then v_elapsed else 0 end));

    if v_remaining <= 0 or v_now >= v_day_end then
        v_used := least(900, v_used + v_elapsed);
        v_started := null;
        v_remaining := greatest(0, 900 - v_used);
    end if;

    update public.advisor_daily_usage
       set used_seconds = least(900, v_used),
           session_started_at = v_started,
           updated_at = v_now
     where telegram_id = p_telegram_id and usage_date = v_today;

    if v_started is not null and v_remaining > 0 then
        v_expires_at := floor(extract(epoch from least(
            v_started + ((900 - v_used) * interval '1 second'),
            v_day_end
        )))::bigint;
    else
        v_expires_at := null;
    end if;

    return jsonb_build_object(
        'used_seconds', least(900, v_used + case when v_started is not null then v_elapsed else 0 end),
        'remaining_seconds', v_remaining,
        'is_active', v_started is not null and v_remaining > 0,
        'was_active', v_was_active,
        'expires_at', v_expires_at
    );
end;
$$;

revoke all on function public.advisor_daily_quota_action(bigint, text) from public, anon, authenticated;
grant execute on function public.advisor_daily_quota_action(bigint, text) to service_role;
