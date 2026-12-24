//! A single SQLite row includes all effects of a state transition.
use crate::codec::{Json, parse};
use host_api::{Codec, Error, Journal, Position, Result, Value, Write, error};
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use std::path::Path;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

pub fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .expect("post-epoch clock")
        .as_millis() as i64
}

fn unavailable(e: rusqlite::Error) -> Error {
    error(
        "AUDIT_UNAVAILABLE",
        format!("sqlite {:?}", e.sqlite_error_code()),
    )
}

pub struct Store {
    db: Connection,
}

fn grant(db: &Connection) -> Result<Value> {
    let raw: Vec<u8> = db
        .query_row("SELECT authority FROM control WHERE id=1", [], |r| r.get(0))
        .map_err(unavailable)?;
    parse(&raw).map_err(|_| error("BROKEN_CHAIN", "invalid authority"))
}

impl Store {
    pub fn open(file: &Path, create: bool, read_only: bool) -> Result<Self> {
        let flags = if create {
            OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_CREATE
        } else if read_only {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        } else {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        };
        let db = Connection::open_with_flags(file, flags | OpenFlags::SQLITE_OPEN_NO_MUTEX)
            .map_err(unavailable)?;
        db.busy_timeout(Duration::from_secs(2))
            .map_err(unavailable)?;
        db.execute_batch("PRAGMA trusted_schema=OFF; PRAGMA foreign_keys=ON;")
            .map_err(unavailable)?;
        if create {
            db.execute_batch("PRAGMA journal_mode=DELETE; PRAGMA synchronous=EXTRA;
                BEGIN IMMEDIATE;
                CREATE TABLE journal(seq INTEGER PRIMARY KEY CHECK(seq>=1), raw BLOB NOT NULL) STRICT;
                CREATE TABLE control(id INTEGER PRIMARY KEY CHECK(id=1), seq INTEGER NOT NULL,
                    digest TEXT NOT NULL, version INTEGER NOT NULL, authority BLOB NOT NULL) STRICT;
                INSERT INTO control VALUES(1,0,printf('%064d',0),0,CAST('null' AS BLOB));
                COMMIT;").map_err(unavailable)?;
        }
        if !read_only {
            db.execute_batch("PRAGMA synchronous=EXTRA;")
                .map_err(unavailable)?;
            let mode: String = db
                .query_row("PRAGMA journal_mode", [], |r| r.get(0))
                .map_err(unavailable)?;
            let level: i64 = db
                .query_row("PRAGMA synchronous", [], |r| r.get(0))
                .map_err(unavailable)?;
            if mode != "delete" || level != 3 {
                return Err(error("AUDIT_UNAVAILABLE", "transaction configuration"));
            }
        }
        let integrity: String = db
            .query_row("PRAGMA quick_check", [], |r| r.get(0))
            .map_err(unavailable)?;
        if integrity != "ok" {
            return Err(error("BROKEN_CHAIN", "sqlite integrity check"));
        }
        Ok(Self { db })
    }
    pub fn unique_id(&self) -> Result<String> {
        self.db
            .query_row("SELECT lower(hex(randomblob(16)))", [], |r| r.get(0))
            .map_err(unavailable)
    }
}

impl Journal for Store {
    fn tip(&self) -> Result<(i64, String, i64)> {
        self.db
            .query_row(
                "SELECT seq,digest,version FROM control WHERE id=1",
                [],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .map_err(unavailable)
    }
    fn authority(&self) -> Result<Value> {
        grant(&self.db)
    }
    fn after(&self, seq: i64) -> Result<Vec<Value>> {
        let mut query = self
            .db
            .prepare("SELECT seq,raw FROM journal WHERE seq>?1 ORDER BY seq")
            .map_err(unavailable)?;
        let mut rows = query.query([seq]).map_err(unavailable)?;
        let mut out = vec![];
        while let Some(row) = rows.next().map_err(unavailable)? {
            let pos: i64 = row.get(0).map_err(unavailable)?;
            let raw: Vec<u8> = row.get(1).map_err(unavailable)?;
            let broken = || error("BROKEN_CHAIN", format!("record {pos}"));
            let record = parse(&raw).map_err(|_| broken())?;
            if raw.len() > 131072
                || Json.encode(&record) != raw
                || record["body"]["seq"].int() != Ok(pos)
            {
                return Err(broken());
            }
            out.push(record);
        }
        Ok(out)
    }
    fn persist(&mut self, record: &Value, operation: Write) -> Result<Position> {
        let tx = self
            .db
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(unavailable)?;
        let (prior, hash, version): (i64, String, i64) = tx
            .query_row(
                "SELECT seq,digest,version FROM control WHERE id=1",
                [],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .map_err(unavailable)?;
        let body = &record["body"];
        let seq = body["seq"].int()?;
        let next = body["version"].int()?;
        let digest = record["hash"].string()?;
        if prior + 1 != seq || hash != body["prev"].text() || digest != Json.digest(body) {
            return Err(error("TAIL_CONFLICT", format!("at {seq}")));
        }
        match operation {
            Write::Append => {}
            Write::Authority { previous, next } => {
                let old = grant(&tx)?;
                if old["epoch"].int().unwrap_or(0) != previous
                    || next["epoch"].int() != Ok(previous + 1)
                {
                    return Err(error("AUTH_CHANGED", "concurrent administrative decision"));
                }
                tx.execute(
                    "UPDATE control SET authority=?1 WHERE id=1",
                    [Json.encode(&next)],
                )
                .map_err(unavailable)?;
            }
            Write::Protected(guard) => {
                let current = grant(&tx)?;
                if version != guard.version {
                    return Err(error("VERSION_CONFLICT", "commit fence"));
                }
                if !current["enabled"].flag()
                    || current["epoch"].int() != Ok(guard.epoch)
                    || current["ref"].text() != guard.approval
                    || current["expires"].int() != Ok(guard.expires)
                    || now() >= guard.expires
                {
                    return Err(error("AUTH_CHANGED", "commit fence"));
                }
            }
        }
        let raw = Json.encode(record);
        if raw.len() > 131072 {
            return Err(error("AUDIT_UNAVAILABLE", "journal size limit"));
        }
        tx.execute(
            "INSERT INTO journal(seq,raw) VALUES(?1,?2)",
            params![seq, raw],
        )
        .map_err(unavailable)?;
        tx.execute(
            "UPDATE control SET seq=?1,digest=?2,version=?3 WHERE id=1",
            params![seq, digest, next],
        )
        .map_err(unavailable)?;
        tx.commit().map_err(unavailable)?;
        Ok(Position {
            seq,
            hash: digest.to_string(),
        })
    }
}
