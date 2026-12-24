-- ink — D1(SQLite) 스키마
-- 적용: wrangler d1 execute ink --remote --file=./schema.sql
--
-- * 기기 토큰(tokens)은 만료 컬럼이 없다 — 폐기(revoked) 전까지 영구 유효.
-- * 페어링 코드(codes)만 5분 TTL(expires) · 1회용(used)이다.
-- * 세션(sessions)은 한 유저·한 블로그에 하나만 둔다(PK: user, blog). 최신 전달이 덮어쓴다.
-- * 쿠키 값은 sessions.blob(AES-GCM 암호문)에만 있고, 평문 컬럼은 없다.

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL DEFAULT '',
  created TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tokens (
  id TEXT PRIMARY KEY,
  user TEXT NOT NULL REFERENCES users(id),
  device TEXT NOT NULL DEFAULT 'default',
  hash TEXT NOT NULL UNIQUE,
  created TEXT NOT NULL,
  used TEXT,
  revoked TEXT
);

CREATE INDEX IF NOT EXISTS tokensuser ON tokens(user);

CREATE TABLE IF NOT EXISTS codes (
  code TEXT PRIMARY KEY,
  user TEXT NOT NULL REFERENCES users(id),
  device TEXT NOT NULL DEFAULT 'default',
  expires TEXT NOT NULL,
  used TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
  user TEXT NOT NULL REFERENCES users(id),
  blog TEXT NOT NULL DEFAULT 'default',
  device TEXT NOT NULL DEFAULT 'default',
  blob TEXT NOT NULL,
  iv TEXT NOT NULL,
  valid INTEGER NOT NULL DEFAULT 1,
  names TEXT NOT NULL DEFAULT '',
  expires TEXT,
  updated TEXT NOT NULL,
  PRIMARY KEY (user, blog)
);
