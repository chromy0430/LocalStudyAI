pub const CONTRACT: i32 = 1;
mod pack;
mod rank;
mod retrieve;
mod semantic;
pub use pack::pdf_path;
pub use retrieve::{Engine, Hit, Request, Response};
pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
