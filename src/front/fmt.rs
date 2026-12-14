//! A source code formatter for HeyVL.
//!
//! The formatter parses a file and prints the resulting AST again. It is
//! deliberately separate from the [`SimplePretty`](crate::pretty::SimplePretty)
//! implementations: those print the AST for debugging and diagnostics (fully
//! parenthesized, desugared, without comments), while the formatter must
//! reproduce the original program exactly. In particular, the formatter
//!
//!  * keeps all comments,
//!  * keeps the parentheses the user wrote and adds no others (the parser
//!    keeps explicit parentheses in the AST, so this is always unambiguous),
//!  * keeps the spelling of operators, literals, and keywords that have
//!    several spellings (e.g. `==>` vs. `→`, `0.50`, `reward` vs. `tick`),
//!  * keeps up to one blank line between declarations and statements.
//!
//! After formatting, [`format_source`] parses the output again and checks that
//! it is equivalent to the input (see [`check_equivalent`]). If that check
//! fails, this is a bug in the formatter and an error is returned instead of
//! the output.

use std::{fmt, ops::Range};

use crate::{
    ast::{
        BinOpKind, Block, DeclKind, DomainDecl, DomainSpec, Expr, ExprKind, FileId, FuncDecl,
        Param, ProcDecl, ProcSpec, QuantVar, Span, Stmt, StmtKind, TyKind, UnOpKind,
    },
    front::parser::{self, ParseError, ParserMode},
    pretty::{Doc, SimplePretty},
};

/// Options for the formatter.
#[derive(Debug, Clone, Copy)]
pub struct FormatOptions {
    /// The maximum line width the formatter tries to keep.
    pub width: usize,
    /// Whether the input is a raw list of statements (like `caesar verify --raw`).
    pub raw: bool,
    /// Which parser to use.
    pub parser_mode: ParserMode,
}

impl Default for FormatOptions {
    fn default() -> Self {
        FormatOptions {
            width: 100,
            raw: false,
            parser_mode: ParserMode::Both,
        }
    }
}

/// Errors that can occur during formatting.
#[derive(Debug)]
pub enum FormatError {
    /// The input could not be parsed.
    Parse(ParseError),
    /// The formatter produced output that is not equivalent to the input. This
    /// is a bug in the formatter.
    NotEquivalent(String),
}

impl fmt::Display for FormatError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            FormatError::Parse(err) => write!(f, "parse error: {err:?}"),
            FormatError::NotEquivalent(msg) => write!(
                f,
                "internal formatter error, the file was not changed: {msg}\n\
                 Please report this as a bug."
            ),
        }
    }
}

/// Format a HeyVL source file.
pub fn format_source(
    file_id: FileId,
    source: &str,
    options: FormatOptions,
) -> Result<String, FormatError> {
    let parsed = Parsed::parse(file_id, source, options)?;
    let output = render(&parsed, source, options.width);
    check_equivalent(file_id, source, &parsed, &output, options)?;
    Ok(output)
}

/// The result of parsing a file.
enum Parsed {
    Decls(Vec<DeclKind>),
    Raw(Block),
}

impl Parsed {
    fn parse(file_id: FileId, source: &str, options: FormatOptions) -> Result<Self, FormatError> {
        if options.raw {
            parser::parse_raw_with_mode(file_id, source, options.parser_mode)
                .map(Parsed::Raw)
                .map_err(FormatError::Parse)
        } else {
            parser::parse_decls_with_mode(file_id, source, options.parser_mode)
                .map(Parsed::Decls)
                .map_err(FormatError::Parse)
        }
    }

    /// The debug pretty-printing of the AST. We use this to compare the
    /// structure of two ASTs.
    fn structure(&self) -> String {
        let mut buf = String::new();
        match self {
            Parsed::Decls(decls) => {
                for decl in decls {
                    decl.pretty().render_fmt(usize::MAX, &mut buf).unwrap();
                    buf.push('\n');
                }
            }
            Parsed::Raw(block) => block
                .node
                .pretty()
                .render_fmt(usize::MAX, &mut buf)
                .unwrap(),
        }
        buf
    }
}

fn render(parsed: &Parsed, source: &str, width: usize) -> String {
    let mut printer = Printer::new(source);
    let doc = match parsed {
        Parsed::Decls(decls) => {
            printer.vertical(decls, source.len(), decl_span, |p, decl| p.decl(decl))
        }
        Parsed::Raw(block) => {
            printer.vertical(&block.node, source.len(), |stmt| stmt.span, Printer::stmt)
        }
    };
    debug_assert_eq!(printer.next_comment, printer.comments.len());
    let mut buf = String::new();
    doc.render_fmt(width, &mut buf).unwrap();
    // remove trailing whitespace on each line and end with exactly one newline
    let mut res: String = buf
        .lines()
        .map(str::trim_end)
        .collect::<Vec<_>>()
        .join("\n");
    let trimmed_len = res.trim_end().len();
    res.truncate(trimmed_len);
    if !res.is_empty() {
        res.push('\n');
    }
    res
}

/// Check that `output` is a faithful formatting of `source`.
///
/// We check that
///  1. the output parses,
///  2. the output contains the same comments in the same order,
///  3. the output contains the same tokens, ignoring whitespace, semicolons,
///     and trailing commas,
///  4. the parsed ASTs have the same structure.
fn check_equivalent(
    file_id: FileId,
    source: &str,
    parsed: &Parsed,
    output: &str,
    options: FormatOptions,
) -> Result<(), FormatError> {
    let reparsed = Parsed::parse(file_id, output, options).map_err(|err| {
        FormatError::NotEquivalent(format!("formatted output does not parse: {err:?}"))
    })?;

    let comments = |text: &str| -> Vec<String> {
        parser::comment_ranges(text)
            .into_iter()
            .map(|range| text[range].trim_end().to_owned())
            .collect()
    };
    if comments(source) != comments(output) {
        return Err(FormatError::NotEquivalent(
            "comments changed during formatting".to_owned(),
        ));
    }

    if normalized_tokens(source) != normalized_tokens(output) {
        return Err(FormatError::NotEquivalent(
            "tokens changed during formatting".to_owned(),
        ));
    }

    if parsed.structure() != reparsed.structure() {
        return Err(FormatError::NotEquivalent(
            "program structure changed during formatting".to_owned(),
        ));
    }
    Ok(())
}

/// Remove comments, whitespace, semicolons, and trailing commas.
fn normalized_tokens(source: &str) -> String {
    let mut res = source.as_bytes().to_owned();
    for range in parser::comment_ranges(source) {
        res[range].fill(b' ');
    }
    let res = String::from_utf8(res).unwrap();
    let res: String = res
        .chars()
        .filter(|ch| !ch.is_whitespace() && *ch != ';')
        .collect();
    res.replace(",)", ")")
}

fn decl_span(decl: &DeclKind) -> Span {
    match decl {
        DeclKind::ProcDecl(proc_decl) => proc_decl.borrow().span,
        DeclKind::DomainDecl(domain_decl) => domain_decl.borrow().span,
        DeclKind::FuncDecl(func_decl) => func_decl.borrow().span,
        DeclKind::AxiomDecl(axiom_decl) => axiom_decl.borrow().span,
        DeclKind::VarDecl(var_decl) => var_decl.borrow().span,
        DeclKind::ProcIntrin(_)
        | DeclKind::FuncIntrin(_)
        | DeclKind::LabelDecl(_)
        | DeclKind::AnnotationDecl(_) => {
            unreachable!("the parser does not produce this declaration")
        }
    }
}

/// The start byte offset of a span.
fn lo(span: Span) -> usize {
    span.start()
}

/// The end byte offset of a span.
fn hi(span: Span) -> usize {
    span.end()
}

/// Text in the source that is not under our control, but must be reproduced.
#[derive(Debug, Clone)]
struct Comment {
    range: Range<usize>,
    is_line: bool,
}

/// The printer walks over the AST in source order. Whenever it prints an AST
/// node, it first prints all comments that come before that node in the
/// source. This way, no comment can get lost.
struct Printer<'a> {
    source: &'a str,
    comments: Vec<Comment>,
    /// Index of the first comment that has not been printed yet.
    next_comment: usize,
}

impl<'a> Printer<'a> {
    fn new(source: &'a str) -> Self {
        let comments = parser::comment_ranges(source)
            .into_iter()
            .map(|range| Comment {
                is_line: source[range.clone()].starts_with("//"),
                range,
            })
            .collect();
        Printer {
            source,
            comments,
            next_comment: 0,
        }
    }

    fn text(&self, span: Span) -> Doc {
        Doc::text(self.source[lo(span)..hi(span)].to_owned())
    }

    fn comment_text(&self, comment: &Comment) -> Doc {
        Doc::text(self.source[comment.range.clone()].trim_end().to_owned())
    }

    /// The next comment that has not been printed yet, if it starts before `pos`.
    fn pop_comment_before(&mut self, pos: usize) -> Option<Comment> {
        let comment = self.comments.get(self.next_comment)?;
        if comment.range.start < pos {
            self.next_comment += 1;
            Some(comment.clone())
        } else {
            None
        }
    }

    /// Print all comments before `pos` inline, e.g. inside an expression.
    fn inline_comments(&mut self, pos: usize) -> Doc {
        let mut res = Doc::nil();
        while let Some(comment) = self.pop_comment_before(pos) {
            res = res.append(self.comment_text(&comment));
            res = if comment.is_line {
                res.append(Doc::hardline())
            } else {
                res.append(Doc::space())
            };
        }
        res
    }

    /// Print all comments before `pos`, each on its own line.
    fn leading_comments(&mut self, pos: usize) -> Doc {
        let mut res = Doc::nil();
        while let Some(comment) = self.pop_comment_before(pos) {
            res = res
                .append(self.comment_text(&comment))
                .append(Doc::hardline());
        }
        res
    }

    /// Print all comments before `pos` at the end of a list, before the
    /// closing delimiter. Returns whether a line break is required after them.
    fn closing_comments(&mut self, pos: usize) -> Closing {
        let mut closing = Closing {
            doc: Doc::nil(),
            needs_break: false,
        };
        while let Some(comment) = self.pop_comment_before(pos) {
            if closing.needs_break {
                closing.doc = closing.doc.append(Doc::hardline());
            } else {
                closing.doc = closing.doc.append(Doc::space());
            }
            closing.doc = closing.doc.append(self.comment_text(&comment));
            closing.needs_break = comment.is_line;
        }
        closing
    }

    /// Print comments that appear after `end`, but on the same line (or that
    /// were inside the node ending at `end`, but could not be printed before).
    /// Returns the end position of the last printed comment.
    fn trailing_comments(&mut self, end: usize) -> (Doc, usize) {
        let mut res = Doc::nil();
        let mut last_end = end;
        let mut after_line_comment = false;
        while let Some(comment) = self.comments.get(self.next_comment).cloned() {
            let start = comment.range.start;
            let is_trailing = start < end
                || self.source[last_end.max(end)..start]
                    .chars()
                    .all(|ch| ch != '\n' && (ch.is_whitespace() || ch == ';'));
            if !is_trailing {
                break;
            }
            self.next_comment += 1;
            let separator = if after_line_comment {
                Doc::hardline()
            } else {
                Doc::space()
            };
            // trailing comments do not count towards the line width, so that
            // they do not cause the code before them to be broken up.
            let comment_text = self.source[comment.range.clone()].trim_end().to_owned();
            res = res
                .append(separator)
                .append(text_with_width(comment_text, 0));
            after_line_comment = comment.is_line;
            last_end = last_end.max(comment.range.end);
        }
        (res, last_end)
    }

    /// Whether there is an empty line between `from` and `to` in the source.
    fn has_blank_line(&self, from: usize, to: usize) -> bool {
        let lines: Vec<&str> = self.source[from..to].split('\n').collect();
        // the first and last segments are the rest of the previous line and
        // the start of the next line.
        lines.len() > 2
            && lines[1..lines.len() - 1]
                .iter()
                .any(|line| line.trim().is_empty())
    }

    /// Print a list of items (declarations, statements, ...) each on its own
    /// line, together with all comments before `region_end`. Blank lines
    /// between items are preserved (but collapsed to one).
    fn vertical<T>(
        &mut self,
        items: &[T],
        region_end: usize,
        span_of: impl Fn(&T) -> Span,
        mut print: impl FnMut(&mut Self, &T) -> Doc,
    ) -> Doc {
        let mut lines: Vec<Doc> = Vec::new();
        let mut prev_end: Option<usize> = None;

        for item in items {
            let span = span_of(item);
            self.comment_lines(lo(span), &mut lines, &mut prev_end);
            let doc = print(self, item);
            let (trailing, end) = self.trailing_comments(hi(span));
            self.push_line(&mut lines, prev_end, lo(span), doc.append(trailing));
            prev_end = Some(end);
        }
        self.comment_lines(region_end, &mut lines, &mut prev_end);
        Doc::intersperse(lines, Doc::hardline())
    }

    /// Push all comments before `pos` as separate lines.
    fn comment_lines(&mut self, pos: usize, lines: &mut Vec<Doc>, prev_end: &mut Option<usize>) {
        while let Some(comment) = self.pop_comment_before(pos) {
            let (start, end) = (comment.range.start, comment.range.end);
            let doc = self.comment_text(&comment);
            self.push_line(lines, *prev_end, start, doc);
            *prev_end = Some(end);
        }
    }

    /// Push a line, preceded by an empty line if there was one in the source.
    fn push_line(&self, lines: &mut Vec<Doc>, prev_end: Option<usize>, start: usize, doc: Doc) {
        if prev_end.is_some_and(|prev_end| self.has_blank_line(prev_end, start)) {
            lines.push(Doc::nil());
        }
        lines.push(doc);
    }

    // ---------------------------------------------------------------------
    // Declarations

    fn decl(&mut self, decl: &DeclKind) -> Doc {
        match decl {
            DeclKind::ProcDecl(proc_decl) => self.proc_decl(&proc_decl.borrow()),
            DeclKind::DomainDecl(domain_decl) => self.domain_decl(&domain_decl.borrow()),
            _ => unreachable!("the parser does not produce this declaration"),
        }
    }

    fn proc_decl(&mut self, proc_decl: &ProcDecl) -> Doc {
        let mut res = Doc::nil();
        if let Some(calculus) = proc_decl.calculus {
            res = res
                .append(Doc::text("@"))
                .append(self.text(calculus.span))
                .append(self.trailing_comments(hi(calculus.span)).0)
                .append(Doc::hardline());
        }
        let keyword = proc_decl.direction.prefix("proc");
        res = res
            .append(self.inline_comments(lo(proc_decl.name.span)))
            .append(Doc::text(keyword))
            .append(Doc::space())
            .append(self.text(proc_decl.name.span))
            .append(self.params(&proc_decl.inputs.node, hi(proc_decl.inputs.span)))
            .append(Doc::text(" -> "))
            .append(self.params(&proc_decl.outputs.node, hi(proc_decl.outputs.span)));

        let body = proc_decl.body.borrow();
        let header_end = body
            .as_ref()
            .map_or(hi(proc_decl.span), |body| lo(body.span));
        if !proc_decl.spec.is_empty() {
            let specs = self.vertical(
                &proc_decl.spec,
                header_end,
                |spec| match spec {
                    ProcSpec::Requires(expr) | ProcSpec::Ensures(expr) => expr.span,
                },
                Printer::proc_spec,
            );
            res = res.append(Doc::hardline().append(specs).nest(4));
        }
        if let Some(body) = &*body {
            let separator = if proc_decl.spec.is_empty() {
                Doc::space()
            } else {
                Doc::hardline()
            };
            res = res.append(separator).append(self.block(body));
        }
        res
    }

    fn proc_spec(&mut self, spec: &ProcSpec) -> Doc {
        let (keyword, expr) = match spec {
            ProcSpec::Requires(expr) => ("pre", expr),
            ProcSpec::Ensures(expr) => ("post", expr),
        };
        Doc::text(keyword)
            .append(Doc::space())
            .append(self.expr(expr))
    }

    fn params(&mut self, params: &[Param], end: usize) -> Doc {
        let docs: Vec<Doc> = params.iter().map(|param| self.param(param)).collect();
        let closing = self.closing_comments(end);
        parens_list(docs, closing)
    }

    fn param(&mut self, param: &Param) -> Doc {
        self.inline_comments(lo(param.span))
            .append(self.text(param.name.span))
            .append(Doc::text(": "))
            .append(self.ty(&param.ty))
    }

    fn ty(&mut self, ty: &TyKind) -> Doc {
        // types are only identifiers and list types, which cannot contain
        // comments that we would need to care about.
        Doc::as_string(ty)
    }

    fn domain_decl(&mut self, domain_decl: &DomainDecl) -> Doc {
        let header = Doc::text("domain ").append(self.text(domain_decl.name.span));
        let end = hi(domain_decl.span);
        let body = self.vertical(
            &domain_decl.body,
            end,
            domain_spec_span,
            Printer::domain_spec,
        );
        header
            .append(Doc::space())
            .append(braces(body, domain_decl.body.is_empty()))
    }

    fn domain_spec(&mut self, spec: &DomainSpec) -> Doc {
        match spec {
            DomainSpec::Function(func_decl) => self.func_decl(&func_decl.borrow()),
            DomainSpec::Axiom(axiom_decl) => {
                let axiom_decl = axiom_decl.borrow();
                Doc::text("axiom ")
                    .append(self.text(axiom_decl.name.span))
                    .append(Doc::space())
                    .append(self.expr(&axiom_decl.axiom))
            }
        }
    }

    fn func_decl(&mut self, func_decl: &FuncDecl) -> Doc {
        let mut res = Doc::text("func ")
            .append(self.text(func_decl.name.span))
            .append(self.params(&func_decl.inputs.node, hi(func_decl.inputs.span)))
            .append(Doc::text(": "))
            .append(self.ty(&func_decl.output));
        if func_decl.computable {
            res = res.append(Doc::text(" @computable"));
        }
        if let Some(body) = &*func_decl.body.borrow() {
            res = res
                .append(Doc::text(" ="))
                .append(Doc::line().append(self.expr(body)).nest(4).group());
        }
        res
    }

    // ---------------------------------------------------------------------
    // Statements

    fn block(&mut self, block: &Block) -> Doc {
        let body = self.vertical(&block.node, hi(block.span), |stmt| stmt.span, Printer::stmt);
        let is_empty = block.node.is_empty() && !self.has_comment_before(hi(block.span));
        braces(body, is_empty)
    }

    fn has_comment_before(&self, pos: usize) -> bool {
        self.comments
            .get(self.next_comment)
            .is_some_and(|comment| comment.range.start < pos)
    }

    /// The source text of the first token of a statement.
    fn keyword(&self, stmt: &Stmt) -> String {
        let rest = &self.source[lo(stmt.span)..hi(stmt.span)];
        let len = rest
            .find(|ch: char| !(ch.is_alphanumeric() || ch == '_'))
            .unwrap_or(rest.len());
        rest[..len].to_owned()
    }

    /// The source text of the token after `if` in a nondeterministic choice.
    fn choice_op(&self, stmt: &Stmt, lhs: &Block) -> Doc {
        let between = &self.source[lo(stmt.span)..lo(lhs.span)];
        let op = between
            .trim_start()
            .strip_prefix("if")
            .expect("choice starts with if");
        let op = self.strip_comments_in(lo(stmt.span) + 2, op);
        Doc::text(op)
    }

    /// Remove the comments contained in `text` (which starts at byte offset
    /// `offset` in the source) and trim whitespace. The comments must still be
    /// printed by the caller.
    fn strip_comments_in(&self, offset: usize, text: &str) -> String {
        let mut bytes = text.as_bytes().to_owned();
        for comment in &self.comments {
            let start = comment.range.start.max(offset);
            let end = comment.range.end.min(offset + text.len());
            if start < end {
                bytes[start - offset..end - offset].fill(b' ');
            }
        }
        String::from_utf8(bytes).unwrap().trim().to_owned()
    }

    fn stmt(&mut self, stmt: &Stmt) -> Doc {
        match &stmt.node {
            StmtKind::Seq(stmts) => {
                let block = crate::ast::Spanned::new(stmt.span, stmts.clone());
                self.block(&block)
            }
            StmtKind::Var(decl_ref, init) => {
                let decl = decl_ref.borrow();
                let mut res = Doc::text("var ")
                    .append(self.text(decl.name.span))
                    .append(Doc::text(": "))
                    .append(self.ty(&decl.ty));
                if let Some(init) = init {
                    res = res.append(Doc::text(" = ")).append(self.expr(init));
                }
                res
            }
            StmtKind::Assign(lhs, rhs) => {
                if lhs.is_empty() {
                    // a procedure call without outputs
                    self.expr(rhs)
                } else {
                    let lhs = Doc::intersperse(
                        lhs.iter().map(|ident| self.text(ident.span)),
                        Doc::text(", "),
                    );
                    lhs.append(Doc::text(" = ")).append(self.expr(rhs))
                }
            }
            StmtKind::Havoc(_, vars) => {
                Doc::text(self.keyword(stmt))
                    .append(Doc::space())
                    .append(Doc::intersperse(
                        vars.iter().map(|ident| self.text(ident.span)),
                        Doc::text(", "),
                    ))
            }
            StmtKind::Assert(_, expr)
            | StmtKind::Assume(_, expr)
            | StmtKind::Compare(_, expr)
            | StmtKind::Tick(expr)
            | StmtKind::Weigh(expr) => {
                let keyword = Doc::text(self.keyword(stmt));
                keyword.append(Doc::space()).append(self.expr(expr))
            }
            StmtKind::Negate(_) | StmtKind::Validate(_) => Doc::text(self.keyword(stmt)),
            StmtKind::Demonic(lhs, rhs)
            | StmtKind::Angelic(lhs, rhs)
            | StmtKind::Additive(lhs, rhs) => {
                let op = self.choice_op(stmt, lhs);
                let head = Doc::text("if ").append(op).append(Doc::space());
                self.branches(head, lhs, rhs, true)
            }
            StmtKind::If(cond, lhs, rhs) => {
                let head = Doc::text("if ")
                    .append(self.expr(cond))
                    .append(Doc::space());
                // the parser creates an empty block with an empty span if
                // there is no else branch.
                let has_else = lo(rhs.span) != hi(rhs.span);
                self.branches(head, lhs, rhs, has_else)
            }
            StmtKind::While(cond, body) => Doc::text("while ")
                .append(self.expr(cond))
                .append(Doc::space())
                .append(self.block(body)),
            StmtKind::Annotation(span, ident, inputs, inner) => {
                let has_parens = self.source[lo(*span)..hi(*span)].trim_end().ends_with(')');
                let mut res = Doc::text("@").append(self.text(ident.span));
                if has_parens {
                    res = res.append(self.args_list(inputs, hi(*span)));
                }
                let (trailing, _) = self.trailing_comments(hi(*span));
                res.append(trailing)
                    .append(Doc::hardline())
                    .append(self.leading_comments(lo(inner.span)))
                    .append(self.stmt(inner))
            }
            StmtKind::Label(ident) => Doc::text("label ").append(self.text(ident.span)),
        }
    }

    fn branches(&mut self, head: Doc, lhs: &Block, rhs: &Block, has_else: bool) -> Doc {
        let mut res = head.append(self.block(lhs));
        if has_else {
            res = res
                .append(Doc::text(" else "))
                .append(self.inline_comments(lo(rhs.span)))
                .append(self.block(rhs));
        }
        res
    }

    // ---------------------------------------------------------------------
    // Expressions

    /// Print call arguments in parentheses, ending before `end`. A single
    /// argument that has its own delimiters (e.g. `f(g(x))`) is not put on
    /// a separate line, so that `@invariant(max(...))` does not need two
    /// levels of indentation.
    fn args_list(&mut self, args: &[Expr], end: usize) -> Doc {
        if let [arg] = args {
            let has_delimiters = match &arg.kind {
                ExprKind::Call(_, _) | ExprKind::Ite(_, _, _) | ExprKind::Subst(..) => true,
                ExprKind::Unary(op, _) => matches!(op.node, UnOpKind::Parens | UnOpKind::Iverson),
                _ => false,
            };
            if has_delimiters && !self.has_comment_before(end) {
                return Doc::text("(").append(self.expr(arg)).append(Doc::text(")"));
            }
        }
        let args: Vec<Doc> = args.iter().map(|arg| self.expr(arg)).collect();
        let closing = self.closing_comments(end);
        parens_list(args, closing)
    }

    fn expr(&mut self, expr: &Expr) -> Doc {
        let comments = self.inline_comments(lo(expr.span));
        let doc = match &expr.kind {
            ExprKind::Var(ident) => self.text(ident.span),
            ExprKind::Call(ident, args) => {
                let name = self.text(ident.span);
                name.append(self.args_list(args, hi(expr.span)))
            }
            ExprKind::Ite(cond, lhs, rhs) => {
                let args = vec![self.expr(cond), self.expr(lhs), self.expr(rhs)];
                let closing = self.closing_comments(hi(expr.span));
                Doc::text("ite").append(parens_list(args, closing))
            }
            ExprKind::Subst(substs, inner) => {
                let [(ident, value)] = substs.as_slice() else {
                    unreachable!("the parser only produces single substitutions")
                };
                let args = vec![self.text(ident.span), self.expr(value), self.expr(inner)];
                let closing = self.closing_comments(hi(expr.span));
                Doc::text("let").append(parens_list(args, closing))
            }
            ExprKind::Binary(_, _, _) => self.binary_chain(expr, true),
            ExprKind::Unary(op, operand) => match op.node {
                UnOpKind::Not | UnOpKind::Non | UnOpKind::Embed => {
                    self.text(op.span).append(self.expr(operand))
                }
                UnOpKind::Iverson | UnOpKind::Parens => {
                    let (open, close) = if op.node == UnOpKind::Iverson {
                        ("[", "]")
                    } else {
                        ("(", ")")
                    };
                    // the delimiters already indent their contents, so an
                    // operator chain directly inside does not need to.
                    let inner = match &operand.kind {
                        ExprKind::Binary(_, _, _) => {
                            let comments = self.inline_comments(lo(operand.span));
                            comments.append(self.binary_chain(operand, false))
                        }
                        _ => self.expr(operand),
                    };
                    let closing = self.closing_comments(hi(expr.span));
                    delimited(open, vec![inner], closing, close)
                }
            },
            ExprKind::Quant(op, vars, ann, body) => {
                let vars =
                    Doc::intersperse(vars.iter().map(|var| self.quant_var(var)), Doc::text(", "));
                let mut head = self.text(op.span).append(Doc::space()).append(vars);
                for trigger in ann.triggers.iter() {
                    let terms: Vec<Doc> = trigger.terms().iter().map(|t| self.expr(t)).collect();
                    let closing = self.closing_comments(hi(trigger.span));
                    head = head
                        .append(Doc::text(" @trigger"))
                        .append(parens_list(terms, closing));
                }
                let body = self.expr(body);
                head.append(Doc::text("."))
                    .append(Doc::line().append(body).nest(4))
                    .group()
            }
            ExprKind::Lit(_) => self.text(expr.span),
            ExprKind::Cast(_) => unreachable!("the parser does not produce casts"),
        };
        comments.append(doc)
    }

    fn quant_var(&mut self, var: &QuantVar) -> Doc {
        match var {
            QuantVar::Shadow(ident) => self.text(ident.span),
            QuantVar::Fresh(decl_ref) => {
                let decl = decl_ref.borrow();
                self.inline_comments(lo(decl.span))
                    .append(self.text(decl.name.span))
                    .append(Doc::text(": "))
                    .append(self.ty(&decl.ty))
            }
        }
    }

    /// Print a chain of binary operators of the same precedence level (e.g.
    /// `a + b - c`) so that it breaks before each operator. If `indent` is
    /// set, the continuation lines are indented.
    fn binary_chain(&mut self, expr: &Expr, indent: bool) -> Doc {
        let level = match &expr.kind {
            ExprKind::Binary(op, _, _) => precedence(op.node),
            _ => unreachable!(),
        };
        let right_assoc = level == precedence(BinOpKind::Impl);

        // collect operands and operators in source order
        let mut operands: Vec<&Expr> = Vec::new();
        let mut ops = Vec::new();
        let mut current = expr;
        loop {
            match &current.kind {
                ExprKind::Binary(op, lhs, rhs) if precedence(op.node) == level => {
                    if right_assoc {
                        operands.push(lhs);
                        ops.push(op.span);
                        current = rhs;
                    } else {
                        operands.push(rhs);
                        ops.push(op.span);
                        current = lhs;
                    }
                }
                _ => {
                    operands.push(current);
                    break;
                }
            }
        }
        if !right_assoc {
            operands.reverse();
            ops.reverse();
        }

        let mut res = self.expr(operands[0]);
        let mut rest = Doc::nil();
        for (op, operand) in ops.into_iter().zip(&operands[1..]) {
            let op = self.inline_comments(lo(op)).append(self.text(op));
            rest = rest
                .append(Doc::line())
                .append(op)
                .append(Doc::space())
                .append(self.expr(operand));
        }
        res = res.append(if indent { rest.nest(4) } else { rest });
        res.group()
    }
}

/// A text document with an explicitly given width for layout decisions.
fn text_with_width(text: String, width: usize) -> Doc {
    let text = ::pretty::Doc::OwnedText(text.into_boxed_str()).into();
    Doc::from(::pretty::Doc::RenderLen(width, text))
}

/// The precedence level of a binary operator, as in the grammar.
fn precedence(op: BinOpKind) -> u8 {
    match op {
        BinOpKind::Mul | BinOpKind::Div | BinOpKind::Mod => 1,
        BinOpKind::Add | BinOpKind::Sub => 2,
        BinOpKind::Inf | BinOpKind::Sup => 3,
        BinOpKind::Lt | BinOpKind::Le | BinOpKind::Ge | BinOpKind::Gt => 4,
        BinOpKind::Eq | BinOpKind::Ne => 5,
        BinOpKind::And => 6,
        BinOpKind::Or => 7,
        BinOpKind::Impl | BinOpKind::CoImpl | BinOpKind::Compare | BinOpKind::CoCompare => 8,
    }
}

fn domain_spec_span(spec: &DomainSpec) -> Span {
    match spec {
        DomainSpec::Function(func_decl) => func_decl.borrow().span,
        DomainSpec::Axiom(axiom_decl) => axiom_decl.borrow().span,
    }
}

/// Comments before a closing delimiter.
struct Closing {
    doc: Doc,
    /// Whether the last comment was a line comment.
    needs_break: bool,
}

/// A comma-separated list in parentheses that is broken into one element per
/// line if it does not fit.
fn parens_list(items: Vec<Doc>, closing: Closing) -> Doc {
    delimited("(", items, closing, ")")
}

fn delimited(open: &'static str, items: Vec<Doc>, closing: Closing, close: &'static str) -> Doc {
    if items.is_empty() && !closing.needs_break {
        return Doc::text(open).append(closing.doc).append(Doc::text(close));
    }
    let before_close = if closing.needs_break {
        Doc::hardline()
    } else {
        Doc::line_()
    };
    Doc::text(open)
        .append(
            Doc::line_()
                .append(Doc::intersperse(items, Doc::text(",").append(Doc::line())))
                .append(closing.doc)
                .nest(4),
        )
        .append(before_close)
        .append(Doc::text(close))
        .group()
}

/// A block in braces whose contents are indented, one item per line.
fn braces(body: Doc, is_empty: bool) -> Doc {
    if is_empty {
        return Doc::text("{}");
    }
    Doc::text("{")
        .append(Doc::hardline().append(body).nest(4))
        .append(Doc::hardline())
        .append(Doc::text("}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fmt(source: &str) -> String {
        format_source(FileId::DUMMY, source, FormatOptions::default()).unwrap()
    }

    fn fmt_raw(source: &str) -> String {
        let options = FormatOptions {
            raw: true,
            ..FormatOptions::default()
        };
        format_source(FileId::DUMMY, source, options).unwrap()
    }

    #[track_caller]
    fn assert_fmt(source: &str, expected: &str) {
        let formatted = fmt(source);
        pretty_assertions::assert_eq!(formatted, expected);
        pretty_assertions::assert_eq!(fmt(&formatted), formatted, "formatting is not idempotent");
    }

    #[test]
    fn keeps_parens_and_spelling() {
        assert_eq!(
            fmt_raw("assume x+y*17;coassert (x ==> 0.50)  \n reward ∞"),
            "assume x + y * 17\ncoassert (x ==> 0.50)\nreward ∞\n"
        );
        assert_eq!(
            fmt_raw("x = !  (a&&b)\ny = ?(b)"),
            "x = !(a && b)\ny = ?(b)\n"
        );
        assert_eq!(
            fmt_raw("if \\cap {} else { tick 1 }"),
            "if \\cap {} else {\n    tick 1\n}\n"
        );
        assert_eq!(fmt_raw("f( a , b, )"), "f(a, b)\n");
    }

    #[test]
    fn proc_decl() {
        assert_fmt(
            "// RUN: @caesar @file\n\n@wp proc f(a:UInt,b:UInt)->(c:UInt) pre ?(a>b) post [c==a] { c=a\n\n\n if a==b {c=b} }\n\
             coproc g() -> () {}\n\
             proc h() -> ()\n",
            "// RUN: @caesar @file\n\n@wp\nproc f(a: UInt, b: UInt) -> (c: UInt)\n    pre ?(a > b)\n    post [c == a]\n{\n    c = a\n\n    if a == b {\n        c = b\n    }\n}\ncoproc g() -> () {}\nproc h() -> ()\n",
        );
    }

    #[test]
    fn domain_decl() {
        assert_fmt(
            "domain D { func f(x: UInt): UInt @computable\n func g(x:UInt):UInt = x+1 // trailing\n axiom ax forall x:UInt @trigger(f(x)). f(x)==g(x) }",
            "domain D {\n    func f(x: UInt): UInt @computable\n    func g(x: UInt): UInt = x + 1 // trailing\n    axiom ax forall x: UInt @trigger(f(x)). f(x) == g(x)\n}\n",
        );
    }

    #[test]
    fn comments() {
        assert_fmt(
            "proc f() -> () {\n    // leading\n    @ast(\n        /* invariant: */    true,\n        /* variant: */ x // line\n    )\n    while x > 0 {\n        x = 0 /* a */ /* b */\n        // end of block\n    }\n}\n// end of file\n",
            "proc f() -> () {\n    // leading\n    @ast(\n        /* invariant: */ true,\n        /* variant: */ x // line\n    )\n    while x > 0 {\n        x = 0 /* a */ /* b */\n        // end of block\n    }\n}\n// end of file\n",
        );
    }

    #[test]
    fn trailing_comments_do_not_break_lines() {
        let comment = "// a long trailing comment that would not fit into the line width at all";
        let source = format!(
            "proc f() -> () {{\n    var a: UInt = f(xxxxxxxxxxxxxxxxxxxx, yyyyyyyyyyyyyyyyy) {comment}\n}}\n"
        );
        assert_eq!(fmt(&source), source);
    }

    #[test]
    fn single_delimited_argument_is_hugged() {
        let source = "proc f() -> () {\n    @invariant(max(\n        aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa,\n        bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\n    ))\n    while true {}\n}\n";
        assert_eq!(fmt(source), source);
    }

    #[test]
    fn long_lines_break() {
        let formatted = fmt(
            "proc f() -> () { assert aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa + bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb + ccccccccccccccccccccccccc }",
        );
        assert_eq!(
            formatted,
            "proc f() -> () {\n    assert aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n        + bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\n        + ccccccccccccccccccccccccc\n}\n"
        );
    }

    #[test]
    fn all_test_files_are_formatted_faithfully() {
        let root = concat!(env!("CARGO_MANIFEST_DIR"), "/tests");
        let mut stack = vec![std::path::PathBuf::from(root)];
        let mut count = 0;
        while let Some(path) = stack.pop() {
            if path.is_dir() {
                stack.extend(std::fs::read_dir(&path).unwrap().map(|e| e.unwrap().path()));
                continue;
            }
            if path.extension().is_none_or(|ext| ext != "heyvl") {
                continue;
            }
            let source = std::fs::read_to_string(&path).unwrap();
            let raw = source.lines().any(|line| line.contains("--raw"));
            let options = FormatOptions {
                raw,
                ..FormatOptions::default()
            };
            let formatted = match format_source(FileId::DUMMY, &source, options) {
                Ok(formatted) => formatted,
                // files that are expected not to parse
                Err(FormatError::Parse(_)) => continue,
                Err(err) => panic!("{}: {err}", path.display()),
            };
            let again = format_source(FileId::DUMMY, &formatted, options).unwrap();
            assert_eq!(formatted, again, "{}: not idempotent", path.display());
            count += 1;
        }
        assert!(count > 50);
    }
}
