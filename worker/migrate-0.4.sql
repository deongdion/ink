-- ink 0.3.0 → 0.4.0 운영 D1 마이그레이션 (기존 행은 그대로 둔다)
-- 적용: wrangler d1 execute ink --remote --file=./migrate-0.4.sql
--
-- 새로 생긴 컬럼만 ALTER TABLE ADD COLUMN 으로 더한다. 한 번만 실행한다.

ALTER TABLE users ADD COLUMN want TEXT;
ALTER TABLE tokens ADD COLUMN role TEXT NOT NULL DEFAULT 'agent';
ALTER TABLE tokens ADD COLUMN blog TEXT;
ALTER TABLE tokens ADD COLUMN nick TEXT;
ALTER TABLE codes ADD COLUMN blog TEXT;
ALTER TABLE codes ADD COLUMN nick TEXT;
ALTER TABLE sessions ADD COLUMN nick TEXT NOT NULL DEFAULT '';
