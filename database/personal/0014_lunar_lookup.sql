BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
CREATE FUNCTION beta.ui_matching_lunar_profiles(actor bigint,bot_id bigint,frequency_arg text,ordinal_arg integer,
 month_arg text,convention_arg text,intercalation_arg text,repeated_arg text,birth_basis_arg text,tod time)
RETURNS TABLE(profile_digest text) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 IF tod IS NULL OR frequency_arg NOT IN ('monthly','annual') OR ordinal_arg NOT BETWEEN 1 AND 30
 THEN RAISE EXCEPTION 'invalid lunar lookup'; END IF;
 RETURN QUERY SELECT p.digest FROM beta.lunar_profile p
 WHERE p.frequency=frequency_arg AND p.ordinal=ordinal_arg AND p.month IS NOT DISTINCT FROM month_arg
 AND p.convention=convention_arg AND p.intercalation=intercalation_arg
 AND p.repeated=repeated_arg AND p.birth_basis=birth_basis_arg
 AND NOT EXISTS(SELECT FROM beta.lunar_profile_withdrawal w WHERE w.profile=p.digest)
 AND EXISTS(SELECT FROM beta.lunar_forecast f WHERE f.profile=p.digest AND f.selected_day IS NOT NULL
   AND f.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (f.selected_day+tod) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp())
 ORDER BY p.digest LIMIT 2;
END $$;
REVOKE ALL ON FUNCTION beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time) TO personal_gateway;
COMMIT;
