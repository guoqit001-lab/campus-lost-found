-- 照片存储键；历史记录保留 NULL
-- PostgreSQL: 可直接执行
-- SQLite: 若列已存在会报错，可忽略
ALTER TABLE reports ADD COLUMN photo_key VARCHAR(128);
