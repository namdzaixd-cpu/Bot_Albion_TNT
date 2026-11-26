-- Xóa bỏ hoàn toàn bảng blacklist, key json_storage cũ của Blacklist/Update Translator
-- và cập nhật RPC dashboard_overview_metrics không còn đọc public.blacklist.

CREATE OR REPLACE FUNCTION public.dashboard_overview_metrics(p_guild_id text)
RETURNS jsonb
LANGUAGE plpgsql
SET search_path = public
AS $$
DECLARE
    corebank_total bigint;
    ai_today bigint;
    siphoned_count bigint;
BEGIN
    IF p_guild_id IS NULL OR btrim(p_guild_id) = '' THEN
        RAISE EXCEPTION 'guild id is required';
    END IF;

    SELECT COALESCE(SUM(amount), 0)::bigint
      INTO corebank_total
      FROM public.core_credited
     WHERE guild_id = p_guild_id
       AND status IN ('credited', 'reverting');

    SELECT COUNT(*)
      INTO ai_today
      FROM public.system_logs
     WHERE guild_id = p_guild_id
       AND lower(module) = 'ai'
       AND created_at >= date_trunc('day', now());

    SELECT COUNT(*)
      INTO siphoned_count
      FROM public.user_economy;

    RETURN jsonb_build_object(
        'corebank_total', corebank_total,
        'ai_today', ai_today,
        'siphoned_count', siphoned_count
    );
END;
$$;

REVOKE ALL ON FUNCTION public.dashboard_overview_metrics(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.dashboard_overview_metrics(text) TO service_role;

DROP TABLE IF EXISTS public.blacklist CASCADE;

DELETE FROM public.json_storage
 WHERE file_name IN ('tnc_updatetranslator_v1.json', 'tnc_blacklist_v1.json');
