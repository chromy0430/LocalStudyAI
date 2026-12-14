use crate::{pack::Pack, rank::*, Result};
use rusqlite::params;
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, VecDeque},
    path::Path,
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc,
    },
    time::{Duration, Instant},
};

#[derive(Deserialize, Default, Debug)]
#[serde(default)]
pub struct Request {
    pub query: String,
    pub platform: String,
    pub version: u32,
    pub pack_id: String,
    pub deadline_ms: Option<u64>,
    pub explain: bool,
    pub mode: String,
    pub no_cache: bool,
}
#[derive(Clone, Serialize, Default)]
pub struct Hit {
    pub card_id: String,
    pub title: String,
    pub intent: String,
    pub answer: String,
    pub formula: String,
    pub constraints: String,
    pub verification: String,
    pub doc_id: String,
    pub pdf: String,
    pub pdf_page: u32,
    pub sha256: String,
    pub section: String,
    pub excerpt: String,
    pub matched: String,
    pub word_rank: usize,
    pub gram_rank: usize,
    pub alias: bool,
    pub features: [f64; 15],
    pub score: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub semantic_score: Option<f64>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub roles: Vec<String>,
}
#[derive(Clone, Serialize, Default)]
pub struct Response {
    pub status: &'static str,
    pub cards: Vec<Hit>,
    pub pack_revision: String,
    pub model_revision: String,
    pub elapsed_ms: f64,
    pub rerank_ms: f64,
    pub cached: bool,
}
impl Response {
    pub fn error(status: &'static str) -> Self {
        Self {
            status,
            ..Self::default()
        }
    }
}
pub struct Engine {
    pack: Pack,
    cache: VecDeque<(String, Response, usize)>,
    bytes: usize,
}
impl Engine {
    pub fn open(path: &Path) -> Result<Self> {
        Ok(Self {
            pack: Pack::open(path)?,
            cache: VecDeque::new(),
            bytes: 0,
        })
    }
    pub fn search(&mut self, r: Request) -> Response {
        self.run(r, Arc::default(), 0, Instant::now())
    }
    pub fn run(
        &mut self,
        mut r: Request,
        token: Arc<AtomicU64>,
        ticket: u64,
        start: Instant,
    ) -> Response {
        let budget = Duration::from_millis(r.deadline_ms.unwrap_or(850).min(850));
        let cancel = move || start.elapsed() >= budget || token.load(Ordering::Relaxed) != ticket;
        let limit = if self.pack.semantic.is_some() {
            1024
        } else {
            256
        };
        let q = if r.query.chars().count() <= limit {
            normalize(&r.query)
        } else {
            String::new()
        };
        let mut response = Response::error("not_found");
        if !r.pack_id.is_empty() && r.pack_id != self.pack.id {
            response.status = "pack_error"
        } else if !q.is_empty()
            && q.chars().count() <= limit
            && matches!(r.platform.as_str(), "" | "excel" | "hancell")
        {
            if q.split_whitespace()
                .any(|w| matches!(w, "한셀" | "한셀에서" | "한셀로"))
                && r.platform.is_empty()
            {
                r.platform = "hancell".into()
            } else if q.contains("엑셀") && r.platform.is_empty() {
                r.platform = "excel".into()
            }
            if r.version == 0
                && (self.pack.semantic.is_none()
                    || q.contains("엑셀")
                    || q.contains("excel")
                    || q.contains("한셀"))
            {
                r.version = q
                    .split_whitespace()
                    .find_map(|s| s.parse::<u32>().ok().filter(|n| (1990..=2099).contains(n)))
                    .unwrap_or(0);
            }
            // The cache is per immutable open connection (pack, model and normalizer).
            let key = format!("{}|{}|{}|{}", r.platform, r.version, r.mode, q);
            let cache = !r.explain && !r.no_cache;
            if let Some((_, old, _)) = self.cache.iter().find(|(k, _, _)| cache && *k == key) {
                response = old.clone();
                response.cached = true;
                response.rerank_ms = 0.;
            } else if !cancel() {
                let result = self
                    .pack
                    .db
                    .progress_handler(1000, Some(cancel.clone()))
                    .map_err(Into::into)
                    .and_then(|_| self.pack.retrieve(&q, &r));
                let _ = self.pack.db.progress_handler(0, None::<fn() -> bool>);
                response = result.unwrap_or_else(|_| Response::error("pack_error"));
                if cache && !cancel() && response.status != "pack_error" {
                    let size = serde_json::to_vec(&response)
                        .map_or(usize::MAX / 2, |v| v.capacity())
                        + key.len()
                        + 512;
                    if size <= 4194304 {
                        while self.bytes + size > 4194304 || self.cache.len() >= 128 {
                            if let Some((_, _, cost)) = self.cache.pop_front() {
                                self.bytes -= cost
                            }
                        }
                        self.bytes += size;
                        self.cache.push_back((key, response.clone(), size));
                    }
                }
            }
        }
        if cancel() {
            response = Response::error("timeout")
        }
        response.pack_revision = self.pack.revision.clone();
        response.model_revision = self.pack.model_revision.clone();
        response.elapsed_ms = start.elapsed().as_secs_f64() * 1000.;
        response
    }
}

#[derive(Default)]
struct Candidate {
    cosine: Option<f64>,
    word: usize,
    gram: usize,
    matched: String,
    alias: bool,
}
fn expr(tokens: impl Iterator<Item = String>) -> String {
    tokens
        .take(32)
        .map(|s| format!("\"{}\"", s.replace('"', "\"\"")))
        .collect::<Vec<_>>()
        .join(" OR ")
}
const FILTER:&str="EXISTS(SELECT 1 FROM compatibility x WHERE x.card_id=q.card_id AND (?2='' OR x.platform IN (?2,'any')) AND (?3=0 OR ?3 BETWEEN x.min_version AND x.max_version))";
impl Pack {
    fn retrieve(&self, q: &str, r: &Request) -> Result<Response> {
        let mut pool = BTreeMap::<String, Candidate>::new();
        let compact = q.replace(' ', "");
        let use_vectors =
            self.semantic.is_some() && !matches!(r.mode.as_str(), "rules" | "rrf" | "lexical");
        let only_vectors = use_vectors && r.mode == "semantic";
        if let Some(encoder) = self
            .semantic
            .as_ref()
            .filter(|_| use_vectors && compact.chars().count() >= 2)
        {
            for m in encoder.search(&self.db, q, r)? {
                pool.entry(m.id).or_default().cosine = Some(m.cosine);
            }
        }
        if !only_vectors && compact.chars().count() >= 2 {
            let word = expr(q.split_whitespace().map(str::to_owned));
            let mut grams2 = grams(q, 2);
            grams2.truncate(16);
            let gram = expr(grams2.into_iter().chain(grams(q, 3)));
            for (table, terms) in [("questions_fts", word), ("grams_fts", gram)] {
                let sql=format!("SELECT q.card_id,q.normalized FROM {table} JOIN questions q ON q.q_id={table}.rowid
                    WHERE {table} MATCH ?1 AND {FILTER} ORDER BY bm25({table}),q.q_id LIMIT 40");
                let mut st = self.db.prepare_cached(&sql)?;
                let mut rows = st.query(params![terms, r.platform, r.version])?;
                let mut i = 0;
                while let Some(row) = rows.next()? {
                    i += 1;
                    let c = pool.entry(row.get(0)?).or_default();
                    let pos = if table == "questions_fts" {
                        &mut c.word
                    } else {
                        &mut c.gram
                    };
                    if *pos == 0 {
                        *pos = i;
                        if table == "grams_fts" || c.matched.is_empty() {
                            c.matched = row.get(1)?
                        }
                    }
                }
            }
        }
        let mut st=self.db.prepare_cached(&format!("SELECT q.card_id,q.normalized,EXISTS(SELECT 1 FROM aliases a WHERE a.canonical=q.card_id AND a.alias=?1)
            FROM questions q WHERE (q.normalized=?1 OR q.card_id IN (SELECT canonical FROM aliases WHERE alias=?1)) AND {FILTER}
            GROUP BY q.card_id ORDER BY q.card_id LIMIT 40"))?;
        let mut rows = st.query(params![q, r.platform, r.version])?;
        while let Some(row) = rows.next()? {
            if only_vectors {
                break;
            }
            let c = pool.entry(row.get(0)?).or_default();
            c.alias = row.get(2)?;
            if c.matched.is_empty() {
                c.matched = row.get(1)?
            }
        }
        let mut st = self.db.prepare_cached(
            "SELECT c.title,c.intent,c.answer,c.formula,c.constraints_text,
            CASE WHEN EXISTS (SELECT 1 FROM compatibility x WHERE x.card_id=c.card_id
                AND x.platform=?2 AND x.verification='draft') THEN 'draft' ELSE c.verification END,
            s.doc_id,d.relative_path,s.pdf_page,d.sha256,s.section,s.excerpt FROM cards c
            JOIN card_sources s USING(card_id) JOIN documents d USING(doc_id)
            WHERE c.card_id=?1 AND s.pdf_page BETWEEN 1 AND d.page_count AND length(d.sha256)=64",
        )?;
        let mut hits = Vec::new();
        for (id, c) in pool {
            let mut hit = st.query_row([&id, &r.platform], |row| {
                Ok(Hit {
                    card_id: id.clone(),
                    title: row.get(0)?,
                    intent: row.get(1)?,
                    answer: row.get(2)?,
                    formula: row.get(3)?,
                    constraints: row.get(4)?,
                    verification: row.get(5)?,
                    doc_id: row.get(6)?,
                    pdf: row.get(7)?,
                    pdf_page: row.get(8)?,
                    sha256: row.get(9)?,
                    section: row.get(10)?,
                    excerpt: row.get(11)?,
                    word_rank: c.word,
                    gram_rank: c.gram,
                    matched: c.matched,
                    semantic_score: c.cosine,
                    alias: c.alias,
                    ..Hit::default()
                })
            })?;
            if hit.title.len() > 400
                || hit.answer.len() > 6400
                || hit.formula.len() > 2048
                || hit.excerpt.is_empty()
                || hit.pdf.len() > 512
                || hit.intent.len() > 1024
            {
                return Err("invalid fields".into());
            }
            hit.features = features(q, &hit);
            hit.score = hit.features[5];
            if use_vectors {
                let roles: String = self
                    .db
                    .prepare_cached("SELECT roles FROM semantic_sections WHERE card_id=?1")?
                    .query_row([&id], |row| row.get(0))?;
                hit.roles = serde_json::from_str(&roles)?;
                if hit.roles.len() > 8 || hit.roles.iter().any(|s| s.len() > 800) {
                    return Err("invalid role list".into());
                }
                let f = hit.features;
                hit.score = hit.semantic_score.unwrap_or(0.);
                if !only_vectors {
                    let unrestricted = ["전체", "전부", "모두", "총계"]
                        .iter()
                        .any(|k| compact.contains(k))
                        && !compact.contains("조건");
                    if unrestricted && is_conditional(&hit.intent) {
                        hit.score -= 0.18
                    }
                    hit.score += 0.065 * f[5] + 0.14 * f[1] + 0.10 * f[2] + 0.12 * f[8]
                        - 0.22 * f[9]
                        + 0.16 * f[10]
                        - 0.32 * f[11]
                        + 1.2 * f[6]
                        + 0.4 * f[7];
                }
            }
            if hit.semantic_score.is_some()
                || hit.features[1] > 0.
                || hit.features[0] > 0.
                || hit.alias
                || hit.features[6] > 0.
            {
                hits.push(hit)
            }
        }
        let sort = |v: &mut Vec<Hit>| v.sort_by(|a, b| b.score.total_cmp(&a.score));
        sort(&mut hits);
        hits.truncate(20);
        let clock = Instant::now();
        let model = self
            .model
            .as_ref()
            .filter(|_| !matches!(r.mode.as_str(), "rrf" | "rules"));
        if r.mode != "rrf" && !use_vectors {
            for h in &mut hits {
                h.score = model.map_or_else(|| rules(&h.features), |m| m.score(&h.features));
            }
            sort(&mut hits);
            if hits.iter().filter(|h| h.features[6] > 0.).count() == 1 {
                let index = hits.iter().position(|h| h.features[6] > 0.).unwrap();
                hits[..=index].rotate_right(1);
            }
        }
        if use_vectors {
            hits.retain(|h| {
                h.semantic_score.is_some()
                    || h.alias
                    || h.features[6] > 0.
                    || h.features[1] >= 0.18
                    || h.features[0] >= 0.15
            });
        }
        let mut status = decide(&compact, &hits, model, self.broken);
        if status == "not_found" && hits.first().is_some_and(|h| h.semantic_score.is_some()) {
            status = "alternatives"
        }
        if !r.explain {
            hits.truncate(if status == "answer" {
                1
            } else if status == "not_found" {
                0
            } else {
                3
            })
        }
        Ok(Response {
            status,
            cards: hits,
            rerank_ms: clock.elapsed().as_secs_f64() * 1000.,
            ..Response::default()
        })
    }
}
fn is_conditional(intent: &str) -> bool {
    intent.contains("조건") || intent.contains("기준에 맞")
}
fn decide(q: &str, hits: &[Hit], model: Option<&Model>, broken: bool) -> &'static str {
    let Some(h) = hits.first() else {
        return "not_found";
    };
    let f = h.features;
    let verified =
        h.verification == "tested" || h.verification == "source_checked" && h.formula.is_empty();
    let exact = f[6] > 0. && hits.iter().filter(|h| h.features[6] > 0.).count() == 1;
    if exact && verified && !broken {
        return "answer";
    }
    if !exact && f[1] < 0.12 && f[0] < 0.12 && !h.alias {
        // Long paraphrases dilute Jaccard. Require agreement on the task and
        // both retrieval channels, and never turn this weak match into an answer.
        if h.word_rank > 0 && h.gram_rank > 0 && f[10] > 0. && f[9] == 0. {
            return if negated(q) {
                "clarify"
            } else {
                "alternatives"
            };
        }
        return "not_found";
    }
    if negated(q)
        || f[9] > 0.
        || f[11] > 0.
        || q.contains("그리고")
        || (op(q) == 2 && (q.contains("합계") || q.contains("합산")))
        || (q.contains("조건") && condition(q) == 0 && matches!(op(q), 1 | 2))
    {
        return "clarify";
    }
    let gap = h.score - hits.get(1).map_or(0., |x| x.score);
    let confident = model.is_some_and(|m| h.score >= m.calibration[0] && gap >= m.calibration[1]);
    if !broken && verified && confident && f[1] >= 0.35 && f[10] > 0. {
        return "answer";
    }
    "alternatives"
}
