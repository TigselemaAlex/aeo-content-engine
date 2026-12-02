-- Local development data, loaded by `supabase db reset` after the migrations.
-- The accounts are for local testing only: example.com is reserved for
-- examples, so no email reaches anyone.
--
--   admin@example.com     admin           password: local-dev-password
--   operator@example.com  operator        password: local-dev-password
--   reviewer@example.com  video_reviewer  password: local-dev-password
--
-- Ids are fixed so tests and later seeds can refer to the same rows.

-- This file is public and creates an admin with a known password, so it must
-- never run on a cloud database (`supabase db reset --remote` would load it).
-- Only the local stack uses Supabase's published default JWT secret; anywhere
-- else this block stops the seed before it writes anything.
do $$
begin
    if current_setting('app.settings.jwt_secret', true) is distinct from
       'super-secret-jwt-token-with-at-least-32-characters-long' then
        raise exception 'seed.sql only runs on the local Supabase database';
    end if;
end
$$;

-- Supabase Auth accounts. Auth reads the token columns as text and fails to
-- sign in when they are null, so they get empty strings. Each account also
-- needs an identity row for email and password sign-in.
insert into auth.users (
    instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, recovery_token, email_change, email_change_token_new
)
select
    '00000000-0000-0000-0000-000000000000', u.id, 'authenticated', 'authenticated', u.email,
    extensions.crypt('local-dev-password', extensions.gen_salt('bf')), now(),
    '{"provider": "email", "providers": ["email"]}', '{}', now(), now(),
    '', '', '', ''
from (values
    ('11111111-1111-1111-1111-111111111111'::uuid, 'admin@example.com'),
    ('22222222-2222-2222-2222-222222222222'::uuid, 'operator@example.com'),
    ('33333333-3333-3333-3333-333333333333'::uuid, 'reviewer@example.com')
) as u (id, email);

insert into auth.identities (
    provider_id, user_id, identity_data, provider, last_sign_in_at, created_at, updated_at
)
select
    u.id::text, u.id,
    jsonb_build_object('sub', u.id::text, 'email', u.email, 'email_verified', true),
    'email', now(), now(), now()
from auth.users as u
where u.id in (
    '11111111-1111-1111-1111-111111111111',
    '22222222-2222-2222-2222-222222222222',
    '33333333-3333-3333-3333-333333333333'
);

-- App profiles. The admin has no creator; the admin created the other two.
insert into public.profiles (id, email, full_name, role, created_by) values
    ('11111111-1111-1111-1111-111111111111', 'admin@example.com', 'Local Admin', 'admin', null),
    ('22222222-2222-2222-2222-222222222222', 'operator@example.com', 'Local Operator', 'operator',
     '11111111-1111-1111-1111-111111111111'),
    ('33333333-3333-3333-3333-333333333333', 'reviewer@example.com', 'Local Reviewer',
     'video_reviewer', '11111111-1111-1111-1111-111111111111');

-- First version of the agency baseline rules (short form). Every client starts
-- from these; a client's Edit Spec only stores what differs. The rules are
-- sent to Claude, so where a value comes from goes in evidence, never in rules.
insert into public.baseline_spec_versions (id, version, spec, change_note, created_by) values (
    'b0000000-0000-0000-0000-000000000001',
    1,
    $spec$
{
  "schema_version": 1,
  "references": [],
  "areas": {
    "format_length": {
      "status": "confirmed",
      "params": { "aspect": "9:16", "min_seconds": 30, "max_seconds": 60 },
      "rules": ["Vertical 9:16, under 60 s"],
      "overrides": [],
      "evidence": "Agency baseline rules, short form"
    },
    "hook": {
      "status": "confirmed",
      "params": {
        "max_seconds": 3,
        "text_on_screen": true,
        "emphasize_keyword": true,
        "keyword_style": { "color": "accent" },
        "allow_cold_open": true
      },
      "rules": [
        "No intro, no greeting, no logo animation",
        "Open with the question or the most surprising line",
        "Style the key word of the hook differently (bold, bigger or accent color) so the viewer knows what the video is about at first glance"
      ],
      "overrides": [],
      "evidence": "Agency baseline rules, short form"
    },
    "pacing": {
      "status": "confirmed",
      "params": {
        "visual_change_every_s": [2, 3],
        "max_static_s": 4,
        "pause_max_ms": 500,
        "keep_emphasis_pauses": true,
        "remove_fillers": true,
        "j_cut_frames": [3, 5],
        "cut_bridge": "punch_in"
      },
      "rules": [
        "A cut every 2 to 3 s",
        "No visual mode (talking head, B roll, text card) lasts more than 15 to 20 s without a switch",
        "Remove every pause over 0.5 s that is not there for emphasis",
        "Use J cuts: the audio of the next clip starts 3 to 5 frames before the visual cut"
      ],
      "overrides": [],
      "evidence": "Agency baseline rules, short form"
    },
    "camera_framing": {
      "status": "confirmed",
      "params": {
        "layout": "speaker_crop",
        "keep_face_visible": true,
        "zoom": { "enabled": true, "max_scale": 1.15, "ease_s": [1, 2] }
      },
      "rules": ["Subtle zoom in (100 to 115%), ease in and ease out, 1 to 2 s each. Never aggressive"],
      "overrides": [],
      "evidence": "Agency baseline rules, short form"
    },
    "captions": {
      "status": "confirmed",
      "params": {
        "position": "lower_third",
        "max_lines": 1,
        "animation_in": "pop",
        "platform_safe_zone": true
      },
      "rules": [
        "Always on, because most people watch muted",
        "Sans serif font, lower third, one line, short phrases",
        "One entrance animation (pop up fade in), no exit animation",
        "Nothing hidden by the platform buttons"
      ],
      "overrides": [],
      "evidence": "Agency baseline rules, short form"
    },
    "fonts_colors": {
      "status": "confirmed",
      "params": {},
      "rules": ["Use the client's fonts and colors, never defaults"],
      "overrides": [],
      "evidence": "Agency QC checklist, pass 1"
    },
    "logo": {
      "status": "confirmed",
      "params": { "visibility": "none" },
      "rules": ["No logo animation in the hook; no logo until the client defines one"],
      "overrides": [],
      "evidence": "Agency baseline rules, short form"
    },
    "broll_assets": {
      "status": "confirmed",
      "params": { "enabled": false, "darken_under_text": true },
      "rules": [
        "Cut to B roll at the moment a concept is introduced and match it to the spoken word",
        "Darken and desaturate B roll when there is text over it"
      ],
      "overrides": [],
      "evidence": "Agency baseline rules, short form. Off in the MVP"
    },
    "music_sound": {
      "status": "confirmed",
      "params": {
        "music": { "enabled": true, "volume_db": -22, "ducking": true },
        "sfx": { "enabled": true, "max_per_minute": 3 },
        "loudness_lufs": -14,
        "true_peak_db": -1
      },
      "rules": [
        "Music bed that matches the tone",
        "2 to 3 sound effects per minute at most, one per transition or emphasized word",
        "Audio at -14 LUFS"
      ],
      "overrides": [],
      "evidence": "Agency baseline rules, short form, and the export example of the agency template. The -1 dBTP true peak is our standard, not an agency rule"
    },
    "graphics_transitions": {
      "status": "confirmed",
      "params": { "transitions": ["cut"], "emojis": false },
      "rules": ["Simple cuts; no flashy transitions"],
      "overrides": [],
      "evidence": "Agency baseline rules"
    },
    "tone": {
      "status": "confirmed",
      "params": {},
      "rules": [],
      "overrides": [],
      "evidence": "Set per client"
    },
    "cta_end_screen": {
      "status": "confirmed",
      "params": {
        "intro_asset_id": null,
        "outro_asset_id": null,
        "end_card": { "enabled": false },
        "caption_cta": "Full video in the comments"
      },
      "rules": [
        "Every Short points to a long form video (\"full video in the comments\")",
        "Story structure: hook, foreshadow the answer, tension (\"but\" or \"then\"), answer, CTA"
      ],
      "overrides": [],
      "evidence": "Agency baseline rules, short form"
    },
    "templates": {
      "status": "confirmed",
      "params": {},
      "rules": [],
      "overrides": [],
      "evidence": "Set per client"
    },
    "export": {
      "status": "confirmed",
      "params": {
        "resolution": "1080x1920",
        "fps": 30,
        "video_codec": "h264",
        "audio_codec": "aac",
        "max_size_mb": 100,
        "file_naming": "{client}_{topic}_v{n}"
      },
      "rules": ["Export settings match the spec exactly (ratio, resolution, fps, audio level, file name)"],
      "overrides": [],
      "evidence": "Agency template, export example, and QC checklist, pass 1"
    },
    "delivery": {
      "status": "confirmed",
      "params": {},
      "rules": ["Send the link plus a changelog: \"You asked for X, we did Y\""],
      "overrides": [],
      "evidence": "Agency QC checklist, pass 2"
    }
  },
  "never_do": [],
  "qc_extras": [
    "Watch the exported file (not the timeline) start to finish",
    "Watch it on a phone, with sound, start to finish"
  ]
}
    $spec$,
    'First version: agency baseline rules for short form',
    '11111111-1111-1111-1111-111111111111'
);

update public.app_settings
set current_baseline_version_id = 'b0000000-0000-0000-0000-000000000001',
    updated_by = '11111111-1111-1111-1111-111111111111',
    updated_at = now()
where id = 1;

-- Demo client. It posts on LinkedIn and X (its Edit Spec: "Shorts, LinkedIn,
-- X"). Its profile (voice and Edit Spec) is saved later from the app, so
-- current_profile_version_id stays empty for now.
insert into public.clients (id, name, post_platforms) values
    ('c0000000-0000-0000-0000-000000000001', 'Guidepost Marketing', '{linkedin,x}');

-- The operator and the video reviewer work on Guidepost.
insert into public.client_assignments (client_id, user_id, created_by) values
    ('c0000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222',
     '11111111-1111-1111-1111-111111111111'),
    ('c0000000-0000-0000-0000-000000000001', '33333333-3333-3333-3333-333333333333',
     '11111111-1111-1111-1111-111111111111');
