//! Static query embeddings. The teacher runs only during PDF compilation.
use crate::{Request, Result};
use rusqlite::{params, Connection};
use std::collections::{HashMap, HashSet};

const DIM: usize = 768;
const MIN_COSINE: f64 = 0.34;
type Vector = [f32; DIM];
pub struct Lexicon(Vec<(String, u8)>);
pub struct Match {
    pub id: String,
    pub cosine: f64,
}
fn vector(bytes: &[u8]) -> Result<Vector> {
    if bytes.len() != DIM {
        return Err("semantic vector dimensions".into());
    }
    let mut vec = [0f32; DIM];
    for (dst, b) in vec.iter_mut().zip(bytes) {
        *dst = (*b as i8) as f32
    }
    normalize(&mut vec)?;
    Ok(vec)
}
fn normalize(vec: &mut Vector) -> Result<()> {
    let norm = vec.iter().map(|v| v * v).sum::<f32>().sqrt();
    if norm < 1e-6 || !norm.is_finite() {
        return Err("invalid semantic vector".into());
    }
    for x in vec {
        *x /= norm
    }
    Ok(())
}

impl Lexicon {
    pub fn load(db: &Connection) -> Result<Self> {
        let mut stmt=db.prepare("SELECT term,weight FROM semantic_terms ORDER BY weight DESC,length(term) DESC,term LIMIT 8193")?;
        let mut lex = Vec::new();
        let mut rows = stmt.query([])?;
        while let Some(row) = rows.next()? {
            let term: String = row.get(0)?;
            let w: u8 = row.get(1)?;
            if term.is_empty() || term.len() > 96 || !(1..=6).contains(&w) || lex.len() >= 8192 {
                return Err("invalid semantic vocabulary".into());
            }
            lex.push((term, w))
        }
        if lex.is_empty() {
            return Err("empty semantic vocabulary".into());
        }
        Ok(Self(lex))
    }

    // Longest phrase first, so a compound does not vote once for every substring.
    fn encode(&self, db: &Connection, query: &str) -> Result<Option<Vector>> {
        let mut compact = String::new();
        let mut starts = HashSet::new();
        for w in query.split_whitespace() {
            starts.insert(compact.len());
            compact.push_str(w);
        }
        let mut used = vec![false; compact.len()];
        let mut items = HashMap::<Vec<u8>, f32>::new();
        let mut stmt = db.prepare_cached("SELECT embedding FROM semantic_terms WHERE term=?1")?;
        for (key, weight) in &self.0 {
            if items.len() >= 64 {
                break;
            }
            let Some((start, _)) = compact.rmatch_indices(key).find(|(i, _)| {
                (*weight >= 4 || starts.contains(i)) && !used[*i..*i + key.len()].iter().any(|x| *x)
            }) else {
                continue;
            };
            used[start..start + key.len()].fill(true);
            let bytes: Vec<u8> = stmt.query_row([key], |row| row.get(0))?;
            // A late action phrase usually describes the desired output. Downweight
            // background vocabulary without discarding the user's earlier constraints.
            let position = (start + key.len()) as f32 / compact.len() as f32;
            let value = if *weight >= 4 {
                *weight as f32 * (0.45 + position * position)
            } else {
                *weight as f32 * 0.48
            };
            let w = items.entry(bytes).or_default();
            *w = w.max(value);
        }
        if items.is_empty() {
            return Ok(None);
        }
        let mut sum = [0f32; DIM];
        let mut items: Vec<_> = items.into_iter().collect();
        items.sort_by(|a, b| a.0.cmp(&b.0));
        for (bytes, weight) in items {
            let v = vector(&bytes)?;
            for (acc, part) in sum.iter_mut().zip(v) {
                *acc += part * weight
            }
        }
        normalize(&mut sum)?;
        Ok(Some(sum))
    }
    pub fn search(&self, db: &Connection, query: &str, r: &Request) -> Result<Vec<Match>> {
        let Some(q) = self.encode(db, query)? else {
            return Ok(vec![]);
        };
        let mut stmt=db.prepare_cached("SELECT s.card_id,s.embedding FROM semantic_sections s
            WHERE EXISTS(SELECT 1 FROM compatibility x WHERE x.card_id=s.card_id
                AND (?1='' OR x.platform IN (?1,'any')) AND (?2=0 OR ?2 BETWEEN x.min_version AND x.max_version))
            ORDER BY s.card_id LIMIT 501")?;
        let mut rows = stmt.query(params![r.platform, r.version])?;
        let mut hits = vec![];
        while let Some(row) = rows.next()? {
            let v = vector(row.get_ref(1)?.as_blob()?)?;
            let cosine = q.iter().zip(v).map(|(a, b)| a * b).sum::<f32>() as f64;
            if cosine >= MIN_COSINE {
                hits.push(Match {
                    id: row.get(0)?,
                    cosine,
                })
            }
        }
        hits.sort_by(|a, b| b.cosine.total_cmp(&a.cosine));
        hits.truncate(20);
        Ok(hits)
    }
}

#[test]
fn malformed_embedding() {
    assert!(vector(&[0; DIM]).is_err());
    assert!(vector(&[1; DIM - 1]).is_err());
    assert!(vector(&[255; DIM]).unwrap()[0] < 0.);
}
