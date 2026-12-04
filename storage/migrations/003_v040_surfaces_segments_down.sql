-- 003_v040_surfaces_segments_down.sql — reverse of 003.
-- gsc_segment_daily first: it references gsc_segments.

DROP TABLE IF EXISTS gsc_segment_daily;
DROP TABLE IF EXISTS gsc_segments;
DROP TABLE IF EXISTS gsc_branded_daily;
DROP TABLE IF EXISTS gsc_multimodal_daily;
DROP TABLE IF EXISTS gsc_appearance_daily;
DROP TABLE IF EXISTS gsc_hourly;
