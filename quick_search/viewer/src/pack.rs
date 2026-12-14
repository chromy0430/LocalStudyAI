use crate::{rank::Model, Hit, Result};
use rusqlite::{limits::Limit, Connection, OpenFlags};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::Read,
    path::{Path, PathBuf},
    time::Duration,
};

const SCHEMA: &str = include_str!("../../contracts/schema.sql");
pub struct Pack {
    pub semantic: Option<crate::semantic::Lexicon>,
    pub db: Connection,
    pub id: String,
    pub revision: String,
    pub model_revision: String,
    pub model: Option<Model>,
    pub broken: bool,
}
fn schema(db: &Connection) -> Result<Vec<(String, String, String)>> {
    let mut st = db.prepare(
        "SELECT type,name,coalesce(sql,'') FROM sqlite_schema ORDER BY type,name LIMIT 80",
    )?;
    let rows = st.query_map([], |r| {
        Ok((
            r.get(0)?,
            r.get(1)?,
            r.get::<_, String>(2)?.replace("\r\n", "\n"),
        ))
    })?;
    Ok(rows.collect::<rusqlite::Result<_>>()?)
}
impl Pack {
    pub fn open(path: &Path) -> Result<Self> {
        let mut file = File::open(path)?;
        let mut head = [0; 16];
        file.read_exact(&mut head)?;
        if &head != b"SQLite format 3\0" || file.metadata()?.len() > 64 * 1024 * 1024 {
            return Err("invalid pack".into());
        }
        let db = Connection::open_with_flags(
            path,
            OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
        )?;
        db.busy_timeout(Duration::from_millis(15))?;
        db.execute_batch("PRAGMA trusted_schema=OFF; PRAGMA query_only=ON; PRAGMA mmap_size=0; PRAGMA cache_size=-4096; PRAGMA temp_store=MEMORY;")?;
        db.set_limit(Limit::SQLITE_LIMIT_LENGTH, 21 * 1024 * 1024)?;
        db.set_limit(Limit::SQLITE_LIMIT_ATTACHED, 0)?;
        let expected = Connection::open_in_memory()?;
        expected.execute_batch(SCHEMA)?;
        let version = db.query_row("PRAGMA user_version", [], |r| r.get::<_, i32>(0))?;
        if version == 2 {
            expected.execute_batch(include_str!("../../contracts/semantic.sql"))?;
        }
        if db.query_row("PRAGMA application_id", [], |r| r.get::<_, i32>(0))? != 1280527153
            || (version != crate::CONTRACT && version != 2)
            || schema(&db)? != schema(&expected)?
        {
            return Err("unsupported schema".into());
        }
        db.set_limit(Limit::SQLITE_LIMIT_LENGTH, 65536)?;
        let meta = |key: &str| {
            db.query_row("SELECT value FROM meta WHERE key=?1", [key], |r| {
                r.get::<_, String>(0)
            })
        };
        if meta("normalizer_version")? != "1" || meta("schema")? != version.to_string() {
            return Err("version".into());
        }
        let (id, revision, data, digest) = (
            meta("pack_id")?,
            meta("revision")?,
            meta("data_sha256")?,
            meta("model")?,
        );
        if id.len() > 96 || revision.len() > 64 || data.len() != 64 {
            return Err("invalid metadata".into());
        }
        let n: i64 = db.query_row("SELECT count(*) FROM questions", [], |r| r.get(0))?;
        let cards: i64 = db.query_row("SELECT count(*) FROM cards", [], |r| r.get(0))?;
        if !(1..=10000).contains(&n) || !(1..=500).contains(&cards) {
            return Err("pack size".into());
        }
        let semantic = if version == 2 {
            let info: serde_json::Value = serde_json::from_str(&meta("semantic")?)?;
            if info["encoder"] != "static-query-v1"
                || info["dimensions"] != 768
                || db.query_row("SELECT count(*) FROM semantic_sections", [], |r| {
                    r.get::<_, i64>(0)
                })? != cards
            {
                return Err("incompatible semantic pack".into());
            }
            Some(crate::semantic::Lexicon::load(&db)?)
        } else {
            None
        };
        let mut model = None;
        let mut model_revision = String::from("baseline");
        if digest != "none" {
            db.set_limit(Limit::SQLITE_LIMIT_LENGTH, 21 * 1024 * 1024)?;
            if let Ok(raw)=db.query_row("SELECT model_json FROM model WHERE feature_spec=1 AND sha256=?1 AND length(cast(model_json AS blob))<=20971520",[&digest],|r|r.get::<_,String>(0)){
                if format!("{:x}",Sha256::digest(raw.as_bytes()))==digest {
                    model=Model::parse(&raw,&data);
                    if model.is_some(){model_revision=digest[..16].to_owned()}
                }
            }
            db.set_limit(Limit::SQLITE_LIMIT_LENGTH, 65536)?;
        }
        Ok(Self {
            semantic,
            db,
            id,
            revision,
            model_revision,
            broken: digest != "none" && model.is_none(),
            model,
        })
    }
}

pub fn pdf_path(pack: &Path, hit: &Hit) -> Result<PathBuf> {
    let name = &hit.pdf;
    if !name.to_ascii_lowercase().ends_with(".pdf")
        || name.starts_with(['.', ' '])
        || name
            .chars()
            .any(|c| !c.is_alphanumeric() && !" .-_()".contains(c))
    {
        return Err("invalid name".into());
    }
    let dir = fs::canonicalize(pack.parent().ok_or("pack path")?)?;
    let pdf = fs::canonicalize(dir.join(name))?;
    if pdf.parent() != Some(dir.as_path())
        || pdf
            .extension()
            .is_none_or(|s| !s.eq_ignore_ascii_case("pdf"))
    {
        return Err("outside pack".into());
    }
    let mut hash = Sha256::new();
    std::io::copy(&mut File::open(&pdf)?, &mut hash)?;
    if format!("{:x}", hash.finalize()) != hit.sha256 {
        return Err("PDF hash mismatch".into());
    }
    Ok(pdf)
}

#[test]
fn refuse_unsafe_or_changed_pdf() {
    let root = std::env::temp_dir().join(format!("quick-search-test-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let pdf = root.join("guide.pdf");
    let pack = root.join("guide.lsk");
    fs::write(&pdf, b"%PDF-1.7").unwrap();
    let mut hit = Hit {
        pdf: "guide.pdf".into(),
        sha256: format!("{:x}", Sha256::digest(b"%PDF-1.7")),
        ..Hit::default()
    };
    assert!(pdf_path(&pack, &hit).is_ok());
    fs::write(&pdf, b"changed").unwrap();
    assert!(pdf_path(&pack, &hit).is_err());
    for name in [
        "../guide.pdf",
        r"\\remote\guide.pdf",
        "file:guide.pdf",
        "guide.exe",
    ] {
        hit.pdf = name.into();
        assert!(pdf_path(&pack, &hit).is_err());
    }
    fs::remove_file(pdf).unwrap();
    fs::remove_dir(root).unwrap();
}
