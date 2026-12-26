SELECT encode(sha256(convert_to(jsonb_build_object(
 'proposal',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.proposal t),
 'occurrence',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.occurrence t),
 'slot',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.slot t),
 'ui_call',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.ui_call t),
 'attempt',(SELECT jsonb_agg(to_jsonb(t) ORDER BY token) FROM beta.attempt t),
 'preferences',(SELECT jsonb_agg(to_jsonb(t) ORDER BY epoch,revision) FROM beta.preference_revision t),
 'preference_change',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.preference_change t),
 'grant',(SELECT jsonb_agg(to_jsonb(t)-'authority_epoch' ORDER BY profile_digest,authorization_version)
              FROM beta.lunar_qualification_grant t),
 'profiles',(SELECT jsonb_agg(to_jsonb(t) ORDER BY digest) FROM beta.lunar_profile t),
 'forecast',(SELECT jsonb_agg(to_jsonb(t) ORDER BY profile,anchor,identity) FROM beta.lunar_forecast t),
 'withdrawal',(SELECT jsonb_agg(to_jsonb(t) ORDER BY profile) FROM beta.lunar_profile_withdrawal t)
 )::text,'UTF8')),'hex');
