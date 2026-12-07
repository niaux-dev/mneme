//! Read an item file, verify it, and write it again (format from the output suffix).
//!
//!     cargo run --example convert -- in.mneme.json out.mneme.parquet

fn main() -> Result<(), mneme::Error> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 3 {
        eprintln!("usage: convert <in> <out>");
        std::process::exit(2);
    }
    let item = mneme::read(&args[1])?;
    mneme::write(&item, &args[2])?;
    println!("{} -> {}  {}", args[1], args[2], item.id());
    Ok(())
}
