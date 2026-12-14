//! The `fmt` command: format HeyVL files.

use std::{
    fs,
    io::{self, IsTerminal, Read, Write},
    path::PathBuf,
    process::ExitCode,
};

use clap::Args;

use crate::{
    ast::{Files, SourceFilePath},
    front::{
        fmt::{FormatError, FormatOptions, format_source},
        parser::ParserMode,
    },
};

#[derive(Debug, Args)]
pub struct FmtCommand {
    /// The files to format. If no files are given, read from standard input
    /// and write to standard output.
    #[arg(name = "FILE")]
    pub files: Vec<PathBuf>,

    /// Do not write any files. Instead, list the files that are not formatted
    /// and exit with a non-zero exit code if there are any.
    #[arg(long)]
    pub check: bool,

    /// The maximum line width.
    #[arg(long, default_value_t = 100)]
    pub width: usize,

    /// Format raw HeyVL statements without any declarations.
    #[arg(short, long)]
    pub raw: bool,

    /// Select which parser behavior to use (see `caesar verify --help`).
    #[arg(long = "parser", value_enum, default_value_t = ParserMode::Both)]
    pub parser_mode: ParserMode,
}

pub fn run_fmt_command(options: FmtCommand) -> ExitCode {
    let format_options = FormatOptions {
        width: options.width,
        raw: options.raw,
        parser_mode: options.parser_mode,
    };

    if options.files.is_empty() {
        let mut source = String::new();
        if let Err(err) = io::stdin().read_to_string(&mut source) {
            eprintln!("Error: could not read standard input: {err}");
            return ExitCode::FAILURE;
        }
        let Some(formatted) =
            format_or_report(SourceFilePath::Builtin, source.clone(), format_options)
        else {
            return ExitCode::FAILURE;
        };
        if options.check {
            return if formatted == source {
                ExitCode::SUCCESS
            } else {
                eprintln!("<stdin> is not formatted");
                ExitCode::FAILURE
            };
        }
        io::stdout().write_all(formatted.as_bytes()).unwrap();
        return ExitCode::SUCCESS;
    }

    let mut failed = false;
    for path in &options.files {
        let source = match fs::read_to_string(path) {
            Ok(source) => source,
            Err(err) => {
                eprintln!("Error: could not read {}: {err}", path.display());
                failed = true;
                continue;
            }
        };
        let file_path = SourceFilePath::Path(path.clone());
        let Some(formatted) = format_or_report(file_path, source.clone(), format_options) else {
            failed = true;
            continue;
        };
        if formatted == source {
            continue;
        }
        if options.check {
            println!("{}", path.display());
            failed = true;
        } else if let Err(err) = fs::write(path, formatted) {
            eprintln!("Error: could not write {}: {err}", path.display());
            failed = true;
        }
    }

    if failed {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}

/// Format the source, or print an error message and return `None`.
fn format_or_report(
    path: SourceFilePath,
    source: String,
    options: FormatOptions,
) -> Option<String> {
    let display_path = path.to_string();
    let mut files = Files::new();
    let file = files.add(path, source).clone();
    match format_source(file.id, &file.source, options) {
        Ok(formatted) => Some(formatted),
        Err(FormatError::Parse(err)) => {
            let mut report = err.diagnostic().into_ariadne(&files);
            if !io::stderr().is_terminal() {
                report = report.with_config(ariadne::Config::default().with_color(false));
            }
            report.finish().eprint(&mut &files).unwrap();
            None
        }
        Err(err @ FormatError::NotEquivalent(_)) => {
            eprintln!("Error: {display_path}: {err}");
            None
        }
    }
}
