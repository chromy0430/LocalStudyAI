use crate::Hit;
use serde::Deserialize;
use std::collections::HashSet;
use unicode_normalization::UnicodeNormalization;

pub fn normalize(s: &str) -> String {
    s.nfkc()
        .map(|c| if c.is_alphanumeric() { c } else { ' ' })
        .flat_map(char::to_lowercase)
        .collect::<String>()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}
pub fn grams(s: &str, n: usize) -> Vec<String> {
    let chars: Vec<_> = s.chars().filter(|&c| c != ' ').collect();
    let mut seen = HashSet::new();
    chars
        .windows(n)
        .map(|x| x.iter().collect::<String>())
        .filter(|x| seen.insert(x.clone()))
        .collect()
}
fn cosine(a: &str, b: &str, n: usize) -> f64 {
    let x: HashSet<_> = grams(a, n).into_iter().collect();
    let y: HashSet<_> = grams(b, n).into_iter().collect();
    x.intersection(&y).count() as f64 / ((x.len() * y.len()).max(1) as f64).sqrt()
}
fn has(s: &str, terms: &[&str]) -> bool {
    terms.iter().any(|v| s.contains(v))
}
pub fn condition(s: &str) -> u8 {
    if has(
        s,
        &[
            "여러",
            "복수",
            "다중",
            "두조건",
            "2개",
            "두개",
            "2조건",
            "이면서",
            "이고",
            "동시에",
            "지역과상태",
        ],
    ) {
        2
    } else if has(s, &["하나", "한조건", "단일", "한개", "1개"]) {
        1
    } else {
        0
    }
}
pub fn op(s: &str) -> u8 {
    if has(s, &["중복", "고유", "유일"]) {
        5
    } else if has(s, &["평균"]) {
        6
    } else if has(
        s,
        &[
            "건수",
            "몇개",
            "개수",
            "갯수",
            "몇건",
            "세기",
            "세어",
            "세줘",
            "몇번",
            "카운트",
        ],
    ) {
        2
    } else if has(s, &["더하", "더해", "합산", "합계", "총합", "합치", "합쳐"]) {
        1
    } else if has(s, &["추출", "모든행", "필터", "전부가져", "모두가져"]) {
        4
    } else if has(s, &["첫번째", "찾기", "조회", "값하나", "불러오"]) {
        3
    } else {
        0
    }
}
pub fn negated(s: &str) -> bool {
    has(
        s,
        &[
            "말고",
            "말아",
            "않",
            "빼고",
            "제외",
            "아닌",
            "삭제",
            "숨기",
            "지워",
            "하지마",
        ],
    )
}
fn compare(a: u8, b: u8) -> [f64; 2] {
    if a == 0 || b == 0 {
        [0., 0.]
    } else if a == b {
        [1., 0.]
    } else {
        [0., 1.]
    }
}
pub fn features(q: &str, h: &Hit) -> [f64; 15] {
    let c = normalize(&format!("{} {} {}", h.title, h.intent, h.matched));
    let x: HashSet<_> = q.split_whitespace().collect();
    let y: HashSet<_> = c.split_whitespace().collect();
    let compact = q.replace(' ', "");
    let intent = normalize(&h.intent).replace(' ', "");
    let [cond, conflict] = compare(condition(&compact), condition(&intent));
    let [act, op_conflict] = compare(op(&compact), op(&intent));
    let rank = |r: usize| if r == 0 { 0. } else { 61. / (60. + r as f64) };
    let a = rank(h.word_rank);
    let b = rank(h.gram_rank);
    [
        x.intersection(&y).count() as f64 / x.union(&y).count().max(1) as f64,
        cosine(q, &c, 2),
        cosine(q, &c, 3),
        a,
        b,
        (a + b) / 2.,
        (q == normalize(&h.title)) as u8 as f64,
        h.alias as u8 as f64,
        cond,
        conflict,
        act,
        op_conflict,
        negated(&compact) as u8 as f64,
        q.chars().count() as f64 / 256.,
        c.chars().count() as f64 / 640.,
    ]
}
pub fn rules(f: &[f64; 15]) -> f64 {
    f[5] + 0.45 * f[0] + 0.75 * f[1] + 0.4 * f[2] + 2. * f[6] + 0.7 * f[7] + 0.7 * f[8] - 1.7 * f[9]
        + 0.95 * f[10]
        - 1.6 * f[11]
}
#[derive(Deserialize)]
pub struct Model {
    pub data_sha256: String,
    schema_version: u32,
    feature_names: Vec<String>,
    weights: [f64; 15],
    bias: f64,
    pub calibration: [f64; 2],
}
impl Model {
    pub fn parse(raw: &str, data: &str) -> Option<Self> {
        let m: Self = serde_json::from_str(raw).ok()?;
        let names: Vec<String> =
            serde_json::from_str(include_str!("../../contracts/features.json")).ok()?;
        (m.schema_version == 1
            && m.data_sha256 == data
            && m.feature_names == names
            && m.weights
                .iter()
                .chain([&m.bias])
                .all(|x| x.is_finite() && x.abs() <= 1000.)
            && m.calibration.iter().all(|x| (0.0..=1.0).contains(x)))
        .then_some(m)
    }
    pub fn score(&self, f: &[f64; 15]) -> f64 {
        let z = self.bias + self.weights.iter().zip(f).map(|(w, x)| w * x).sum::<f64>();
        if z >= 0. {
            1. / (1. + (-z).exp())
        } else {
            z.exp() / (1. + z.exp())
        }
    }
}
#[test]
fn query_tokens() {
    assert_eq!(normalize("  ＳｕｍＩＦ* '합  계'  "), "sumif 합 계");
    assert_eq!(grams("한 글한글", 2), ["한글", "글한"]);
    assert_ne!(condition("두조건"), condition("한조건"));
    assert_ne!(op("건수"), op("합산"));
}
